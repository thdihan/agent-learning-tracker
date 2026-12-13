"""REST endpoints for the learner's own edits: goals, modules and topics, by hand.

Each one goes through ``editing`` (or ``services``) and ``record_action`` with ``actor="you"``,
like any MCP tool, so the dashboard refreshes and the change can be undone.
"""

from collections.abc import Callable
from datetime import date
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from . import checks, editing, learner_log, planning, services
from . import undo as undo_svc
from .db import session_scope
from .models import DailyPlan
from .services import BlockIn, Text, TopicIn


class GoalNew(BaseModel):
    title: Text = Field(min_length=1)
    description: Text = ""
    target_date: date | None = None
    hours_per_week: float | None = Field(default=None, gt=0, le=100)


class Move(BaseModel):
    direction: editing.Direction


class Pause(BaseModel):
    paused: bool


class StartPlan(BaseModel):
    hours: float | None = Field(default=None, gt=0, le=16)


class AddTopic(BaseModel):
    topic_id: int


class ItemMark(BaseModel):
    kind: Literal["concept", "outcome"]
    item: str = Field(min_length=1, description="The concept or outcome, as the topic words it.")
    done: bool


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
    return {"id": topic.id, "kind": topic.kind, "title": topic.title, "warnings": editing.topic_warnings(topic)}


def router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.patch("/profile")
    def update_profile(body: services.ProfileIn) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = undo_svc.profile_before(s, body)
            profile = services.update_profile(s, body)
            names = ", ".join(k.replace("_", " ") for k in body.model_dump(exclude_none=True)) or "nothing"
            return "update_preferences", f"You updated your settings: {names}", undo, profile.model_dump(mode="json")

        return _run(go)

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

    @api.post("/roadmaps/check")
    def check_roadmap(body: dict[str, Any]) -> dict[str, Any]:
        """Read a pasted or uploaded roadmap JSON and report what is wrong, writing nothing."""
        _doc, report = services.check_roadmap_doc(body)
        return report

    @api.post("/roadmaps/import")
    def import_roadmap(body: dict[str, Any]) -> dict[str, Any]:
        """Start a draft goal from a roadmap JSON. Shape errors and oversized topics are refused;
        missing detail is only advice for the learner."""

        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            doc, report = services.check_roadmap_doc(body)
            if doc is None or not report["ok"]:
                raise services.DomainError("The roadmap cannot be imported: " + "; ".join(report["errors"][:10]))
            goal = services.create_goal(s, doc.title, doc.description, doc.target_date, doc.hours_per_week)
            services.set_goal_structure(s, goal.id or 0, doc.modules)
            summary = f"You imported roadmap '{goal.title}' ({report['topics']} topics)"
            return "import_roadmap", summary, {"kind": "draft", "goal_id": goal.id}, {"id": goal.id, **report}

        return _run(go)

    @api.patch("/goals/{goal_id}")
    def update_goal(goal_id: int, body: editing.GoalEdit) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, goal_id)
            goal = editing.update_goal(s, goal_id, body)
            return "update_goal", f"You edited goal '{goal.title}'", undo, {"id": goal.id, "title": goal.title}

        return _run(go)

    @api.post("/goals/{goal_id}/pause")
    def pause(goal_id: int, body: Pause) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = undo_svc.pause_before(s, goal_id)
            goal = services.pause_goal(s, goal_id, body.paused)
            verb = "paused" if body.paused else "resumed"
            return (
                "pause_goal",
                f"You {verb} goal '{goal.title}'",
                undo,
                {"id": goal.id, "paused": goal.paused_at is not None},
            )

        return _run(go)

    @api.get("/day")
    def day() -> dict[str, Any]:
        with session_scope() as s:
            return services.day_budget(s)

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

    @api.post("/modules/{module_id}/sections")
    def add_section(module_id: int, body: editing.SectionNew) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _module_goal(s, module_id))
            section = editing.add_section(s, module_id, body)
            return "add_section", f"You added section '{section.title}'", undo, _topic_out(s, section.id or 0)

        return _run(go)

    @api.patch("/topics/{topic_id}")
    def update_topic(topic_id: int, body: editing.TopicEdit) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _topic_goal(s, topic_id))
            topic = editing.update_topic(s, topic_id, body)
            return "update_topic", f"You edited {topic.kind} '{topic.title}'", undo, _topic_out(s, topic_id)

        return _run(go)

    @api.post("/topics/{topic_id}/move")
    def move_topic(topic_id: int, body: Move) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _topic_goal(s, topic_id))
            topic = editing.move_topic(s, topic_id, body.direction)
            return "move_topic", f"You moved {topic.kind} '{topic.title}' {body.direction}", undo, {"id": topic.id}

        return _run(go)

    @api.post("/topics/{topic_id}/remove")
    def remove_topic(topic_id: int) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _topic_goal(s, topic_id))
            topic = editing.remove_topic(s, topic_id)
            return "remove_topic", f"You removed {topic.kind} '{topic.title}'", undo, {"id": topic.id}

        return _run(go)

    @api.post("/topics/{topic_id}/split")
    def split_topic(topic_id: int, body: Split) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = editing.snapshot(s, _topic_goal(s, topic_id))
            original = s.get(editing.Topic, topic_id)
            title = original.title if original else f"topic {topic_id}"
            where = editing.split_topic(s, topic_id, body.parts)
            summary = f"You split '{title}' into {len(body.parts)} parts"
            return "split_topic", summary, undo, _topic_out(s, where.id or 0)

        return _run(go)

    # --- today's plan by hand ---------------------------------------------------------------

    def _plan_out(s: Session, plan: DailyPlan) -> dict[str, Any]:
        return {**services.plan_dict(s, plan), "warnings": planning.plan_warnings(s, plan)}

    def _plan_undo(s: Session, plan: DailyPlan) -> dict[str, Any]:
        return undo_svc.plan_before(s, plan.goal_id, plan.day)

    def _plan_of_block(s: Session, block_id: int) -> DailyPlan:
        return planning._block(s, block_id)[1]

    def _plan(s: Session, plan_id: int) -> DailyPlan:
        plan = s.get(DailyPlan, plan_id)
        if plan is None:
            raise services.DomainError(f"No plan with id {plan_id}.")
        return plan

    @api.get("/goals/{goal_id}/plan/candidates")
    def plan_candidates(goal_id: int) -> list[dict[str, Any]]:
        with session_scope() as s:
            try:
                return planning.candidates(s, goal_id)
            except services.DomainError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.get("/goals/{goal_id}/plan/warnings")
    def plan_warnings(goal_id: int) -> list[str]:
        with session_scope() as s:
            plan = planning._plan_for(s, goal_id, services.today(s))
            return planning.plan_warnings(s, plan) if plan else []

    @api.post("/goals/{goal_id}/plan/start")
    def start_plan(goal_id: int, body: StartPlan) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = undo_svc.plan_before(s, goal_id, None)
            plan = planning.start_plan(s, goal_id, body.hours)
            return "start_plan", f"You started a plan for {plan.day.isoformat()}", undo, _plan_out(s, plan)

        return _run(go)

    @api.post("/goals/{goal_id}/plan/topics")
    def add_topic_today(goal_id: int, body: AddTopic) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = undo_svc.plan_before(s, goal_id, None)
            plan, block = planning.add_topic_today(s, goal_id, body.topic_id)
            return "add_to_today", f"You added '{block.title}' to today's plan", undo, _plan_out(s, plan)

        return _run(go)

    @api.patch("/plans/{plan_id}")
    def update_plan(plan_id: int, body: planning.PlanEdit) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = _plan_undo(s, _plan(s, plan_id))
            plan = planning.update_plan(s, plan_id, body)
            return "update_plan", f"You edited the plan for {plan.day.isoformat()}", undo, _plan_out(s, plan)

        return _run(go)

    @api.post("/plans/{plan_id}/blocks")
    def add_block(plan_id: int, body: BlockIn) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            plan = _plan(s, plan_id)
            undo = _plan_undo(s, plan)
            block = planning.add_block(s, plan_id, body)
            return "add_block", f"You added '{block.title}' to the plan", undo, _plan_out(s, plan)

        return _run(go)

    @api.patch("/plan-blocks/{block_id}")
    def update_block(block_id: int, body: planning.BlockEdit) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            plan = _plan_of_block(s, block_id)
            undo = _plan_undo(s, plan)
            block = planning.update_block(s, block_id, body)
            return "update_block", f"You edited '{block.title}'", undo, _plan_out(s, plan)

        return _run(go)

    @api.post("/plan-blocks/{block_id}/move")
    def move_block(block_id: int, body: Move) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            plan = _plan_of_block(s, block_id)
            undo = _plan_undo(s, plan)
            block = planning.move_block(s, block_id, body.direction)
            return "move_block", f"You moved '{block.title}' {body.direction}", undo, _plan_out(s, plan)

        return _run(go)

    @api.post("/plan-blocks/{block_id}/remove")
    def remove_block(block_id: int) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            plan = _plan_of_block(s, block_id)
            undo = _plan_undo(s, plan)
            block = planning.remove_block(s, block_id)
            return "remove_block", f"You removed '{block.title}' from the plan", undo, _plan_out(s, plan)

        return _run(go)

    # --- logs by hand -------------------------------------------------------------------------

    @api.post("/goals/{goal_id}/logs")
    def log_by_hand(goal_id: int, body: learner_log.LogIn) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            result = learner_log.log_by_hand(s, goal_id, body)
            log_id = result["log_id"]
            n = len(result["applied"])
            hours_txt = f", {body.hours:g} h" if body.hours else ""
            moved = f": you set {n} topic{'s' if n != 1 else ''}" if n else ""
            summary = f"You logged {result['day']}{hours_txt}{moved}"
            # The log and its levels go together: undo voids the levels, then removes the log.
            undo = {
                "kind": "multi",
                "steps": [
                    {"kind": "log", "log_id": log_id},
                    {
                        "kind": "matches",
                        "log_id": log_id,
                        "after_event": 0,
                        "after_check": 0,
                        "matched_at": None,
                        "coverage_before": None,
                        "coverage_after": None,
                    },
                ],
            }
            return "submit_log", summary, undo, result

        return _run(go)

    @api.post("/topics/{topic_id}/items")
    def mark_item(topic_id: int, body: ItemMark) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            result = checks.set_item(s, topic_id, body.kind, body.item, body.done, services.today(s))
            if not result["changed"]:
                state = "done" if body.done else "open"
                raise services.DomainError(f"That {body.kind} is already {state}.")
            verb = "ticked" if body.done else "unticked"
            summary = f"You {verb} '{result['item']}' in '{result['title']}'"
            return "mark_topic_items", summary, checks.undo_spec(result["ids"]), result

        return _run(go)

    @api.post("/logs/{log_id}/levels")
    def set_levels(log_id: int, body: list[learner_log.LevelIn]) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = undo_svc.log_matches_before(s, log_id)
            result = learner_log.set_levels(s, log_id, body)
            n = len(result["applied"])
            return "record_log_matches", f"You set {n} topic level{'s' if n != 1 else ''} for a log", undo, result

        return _run(go)

    return api
