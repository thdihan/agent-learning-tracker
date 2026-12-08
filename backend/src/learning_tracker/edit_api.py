"""REST endpoints for the learner's own edits: goals, modules and topics, by hand.

Each one goes through ``editing`` (or ``services``) and ``record_action`` with ``actor="you"``,
like any MCP tool, so the dashboard refreshes and the change can be undone.
"""

from collections.abc import Callable
from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from . import editing, services
from . import undo as undo_svc
from .db import session_scope
from .services import Text, TopicIn


class GoalNew(BaseModel):
    title: Text = Field(min_length=1)
    description: Text = ""
    target_date: date | None = None
    hours_per_week: float | None = Field(default=None, gt=0, le=100)


class Move(BaseModel):
    direction: editing.Direction


class Split(BaseModel):
    parts: list[TopicIn] = Field(min_length=2, max_length=12)


def _run(fn: Callable[[Session], tuple[str, str, dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    """Run one edit: ``fn`` returns (tool, summary, undo spec, response). Rule breaks become 400s."""
    with session_scope() as s:
        try:
            tool, summary, undo, result = fn(s)
        except services.DomainError as exc:
            code = 404 if str(exc).startswith("No ") else 400
            raise HTTPException(status_code=code, detail=str(exc)) from exc
        services.record_action(s, tool, summary, result, undo=undo, actor="you")
        return result


def _topic_out(s: Session, topic_id: int) -> dict[str, Any]:
    topic = s.get(editing.Topic, topic_id)
    assert topic is not None
    is_parent = bool(editing._live_children(s, topic))
    return {"id": topic.id, "title": topic.title, "warnings": editing.topic_warnings(topic, is_parent)}


def router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.post("/goals")
    def create_goal(body: GoalNew) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            goal = services.create_goal(s, body.title.strip(), body.description, body.target_date, body.hours_per_week)
            return (
                "create_goal",
                f"You started goal '{goal.title}'",
                {"kind": "goal", "goal_id": goal.id},
                {
                    "id": goal.id,
                    "title": goal.title,
                },
            )

        return _run(go)

    @api.patch("/goals/{goal_id}")
    def update_goal(goal_id: int, body: editing.GoalEdit) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, goal_id)
            goal = editing.update_goal(s, goal_id, body)
            return "update_goal", f"You edited goal '{goal.title}'", undo, {"id": goal.id, "title": goal.title}

        return _run(go)

    @api.post("/goals/{goal_id}/approve")
    def approve(goal_id: int) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            was_draft = services.get_goal(s, goal_id).status == "draft"
            goal = editing.approve_draft(s, goal_id)
            undo = {"kind": "activation", "goal_id": goal_id} if was_draft else undo_svc.none("It was already active.")
            return (
                "activate_goal",
                f"You approved the roadmap for '{goal.title}'",
                undo,
                {
                    "id": goal.id,
                    "status": goal.status,
                    "warnings": services.stored_gaps(s, goal_id),
                },
            )

        return _run(go)

    @api.post("/goals/{goal_id}/modules")
    def add_module(goal_id: int, body: editing.ModuleNew) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, goal_id)
            module = editing.add_module(s, goal_id, body)
            return "add_module", f"You added module '{module.title}'", undo, {"id": module.id, "title": module.title}

        return _run(go)

    def _module_goal(s: Session, module_id: int) -> int:
        return editing._module(s, module_id)[1].id or 0

    def _topic_goal(s: Session, topic_id: int) -> int:
        return editing._topic(s, topic_id)[2].id or 0

    @api.patch("/modules/{module_id}")
    def update_module(module_id: int, body: editing.ModuleEdit) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _module_goal(s, module_id))
            module = editing.update_module(s, module_id, body)
            return (
                "update_module",
                f"You edited module '{module.title}'",
                undo,
                {"id": module.id, "title": module.title},
            )

        return _run(go)

    @api.post("/modules/{module_id}/move")
    def move_module(module_id: int, body: Move) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _module_goal(s, module_id))
            module = editing.move_module(s, module_id, body.direction)
            return "move_module", f"You moved module '{module.title}' {body.direction}", undo, {"id": module.id}

        return _run(go)

    @api.post("/modules/{module_id}/remove")
    def remove_module(module_id: int) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _module_goal(s, module_id))
            module = editing.remove_module(s, module_id)
            return "remove_module", f"You removed module '{module.title}'", undo, {"id": module.id}

        return _run(go)

    @api.post("/modules/{module_id}/topics")
    def add_topic(module_id: int, body: editing.TopicNew) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _module_goal(s, module_id))
            topic = editing.add_topic(s, module_id, body)
            return "add_topic", f"You added topic '{topic.title}'", undo, _topic_out(s, topic.id or 0)

        return _run(go)

    @api.patch("/topics/{topic_id}")
    def update_topic(topic_id: int, body: editing.TopicEdit) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _topic_goal(s, topic_id))
            topic = editing.update_topic(s, topic_id, body)
            return "update_topic", f"You edited topic '{topic.title}'", undo, _topic_out(s, topic_id)

        return _run(go)

    @api.post("/topics/{topic_id}/move")
    def move_topic(topic_id: int, body: Move) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _topic_goal(s, topic_id))
            topic = editing.move_topic(s, topic_id, body.direction)
            return "move_topic", f"You moved topic '{topic.title}' {body.direction}", undo, {"id": topic.id}

        return _run(go)

    @api.post("/topics/{topic_id}/remove")
    def remove_topic(topic_id: int) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _topic_goal(s, topic_id))
            topic = editing.remove_topic(s, topic_id)
            return "remove_topic", f"You removed topic '{topic.title}'", undo, {"id": topic.id}

        return _run(go)

    @api.post("/topics/{topic_id}/split")
    def split_topic(topic_id: int, body: Split) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _topic_goal(s, topic_id))
            topic = editing.split_topic(s, topic_id, body.parts)
            summary = f"You split '{topic.title}' into {len(body.parts)} subtopics"
            return "split_topic", summary, undo, _topic_out(s, topic_id)

        return _run(go)

    return api
