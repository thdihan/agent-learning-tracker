"""REST endpoints for focuses: the learner's short-term goals (see ``focus``).

Every write goes through ``focus`` and ``record_action(..., actor="you")`` with an undo record,
like the MCP tools, so the dashboard refreshes and the change can be undone.
"""

from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from . import focus, services
from .db import session_scope
from .services import Text


class Picks(BaseModel):
    picks: list[focus.Pick] = Field(min_length=1)


class Tick(BaseModel):
    level: int | None = Field(default=None, ge=1, le=3, description="Default: the item's target level.")
    note: Text = ""


def _run(fn: Callable[[Session], tuple[str, str, dict[str, Any], dict[str, Any]]]) -> dict[str, Any]:
    with session_scope() as s:
        try:
            tool, summary, undo, result = fn(s)
        except services.DomainError as exc:
            code = 404 if str(exc).startswith("No ") else 400
            raise HTTPException(status_code=code, detail=str(exc)) from exc
        services.record_action(s, tool, summary, result, undo=undo, actor="you")
        return result


def router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/focuses")
    def list_focuses(goal_id: int | None = None, include_closed: bool = False) -> list[dict[str, Any]]:
        with session_scope() as s:
            return focus.list_focuses(s, goal_id, include_closed)

    @api.get("/focuses/{focus_id}")
    def get_focus(focus_id: int) -> dict[str, Any]:
        with session_scope() as s:
            try:
                return focus.focus_dict(s, focus.get_focus(s, focus_id))
            except services.DomainError as exc:
                raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.post("/focuses")
    def create_focus(body: focus.FocusNew) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            out = focus.create_focus(s, body, actor="you")
            f = out["focus"]
            summary = f"You started focus '{f['title']}' ({f['total']} topics)"
            return "create_focus", summary, {"kind": "focus_new", "focus_id": f["id"]}, out

        return _run(go)

    @api.post("/focuses/{focus_id}/picks")
    def add_picks(focus_id: int, body: Picks) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = focus.snapshot(s, focus_id)
            out = focus.add_picks(s, focus_id, body.picks)
            summary = f"You added {out['added']} topics to focus '{out['focus']['title']}'"
            return "add_to_focus", summary, undo, out

        return _run(go)

    @api.patch("/focuses/{focus_id}")
    def update_focus(focus_id: int, body: focus.FocusEdit) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            undo = focus.snapshot(s, focus_id)
            before = focus.get_focus(s, focus_id).status
            f = focus.update_focus(s, focus_id, body)
            if body.status and body.status != before:
                verb = {"active": "started" if before == "proposed" else "reopened", "closed": "closed"}[body.status]
                summary = f"You {verb} focus '{f.title}'"
            else:
                summary = f"You edited focus '{f.title}'"
            return "update_focus", summary, undo, focus.focus_dict(s, f)

        return _run(go)

    @api.post("/focus-items/{item_id}/remove")
    def remove_item(item_id: int) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            item = s.get(focus.FocusItem, item_id)
            if item is None:
                raise services.DomainError(f"No focus item with id {item_id}.")
            undo = focus.snapshot(s, item.focus_id)
            topic = s.get(focus.Topic, item.topic_id)
            f = focus.remove_item(s, item_id)
            summary = f"You took '{topic.title if topic else 'a topic'}' out of focus '{f.title}'"
            return "remove_from_focus", summary, undo, focus.focus_dict(s, f)

        return _run(go)

    @api.post("/focus-items/{item_id}/done")
    def tick(item_id: int, body: Tick) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            item = s.get(focus.FocusItem, item_id)
            before_event, before_done = (item.event_id, item.done_at) if item else (None, None)
            item, event = focus.complete_item(s, item_id, body.level, body.note, actor="you")
            topic = s.get(focus.Topic, item.topic_id)
            level = focus.Mastery(event.level).name.lower()
            summary = f"You finished '{topic.title if topic else 'a topic'}' ({level})"
            f = focus.focus_dict(s, focus.get_focus(s, item.focus_id))
            return "complete_focus_item", summary, focus.tick_undo(item, event, before_event, before_done), f

        return _run(go)

    @api.post("/focus-items/{item_id}/reopen")
    def untick(item_id: int) -> dict[str, Any]:
        def go(s: Session) -> tuple[str, str, dict[str, Any], dict[str, Any]]:
            item, event = focus.reopen_item(s, item_id)
            topic = s.get(focus.Topic, item.topic_id)
            summary = f"You reopened '{topic.title if topic else 'a topic'}'"
            f = focus.focus_dict(s, focus.get_focus(s, item.focus_id))
            return "reopen_focus_item", summary, {"kind": "focus_untick", "event_id": event.id}, f

        return _run(go)

    return api
