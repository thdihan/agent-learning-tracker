"""REST for re-planning a goal that is behind (see ``replan``).

The learner is the approver, so their re-plan applies directly as one roadmap edit, recorded with
``actor="you"`` and a whole-roadmap snapshot undo (the target date is part of the snapshot).
"""

from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from . import editing, replan, services
from .db import session_scope


class ReplanIn(BaseModel):
    """Send target_date to move the date (null drops it), cut_topic_ids to remove topics, or both."""

    target_date: date | None = None
    cut_topic_ids: list[int] = Field(default_factory=list, max_length=200)


def _http(exc: services.DomainError) -> HTTPException:
    return HTTPException(status_code=404 if str(exc).startswith("No ") else 400, detail=str(exc))


def router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/goals/{goal_id}/replan")
    def options(goal_id: int) -> dict[str, Any]:
        with session_scope() as s:
            try:
                return replan.options(s, goal_id)
            except services.DomainError as exc:
                raise _http(exc) from exc

    @api.post("/goals/{goal_id}/replan")
    def apply(goal_id: int, body: ReplanIn) -> dict[str, Any]:
        with session_scope() as s:
            try:
                undo = editing.snapshot(s, goal_id)
                set_date = "target_date" in body.model_fields_set
                result, _warnings = replan.apply_by_hand(s, goal_id, body.target_date, set_date, body.cut_topic_ids)
            except services.DomainError as exc:
                raise _http(exc) from exc
            goal = services.get_goal(s, goal_id)
            services.record_action(
                s,
                "replan",
                f"You re-planned '{goal.title}': {'; '.join(result['changes'])}",
                {"goal_id": goal_id},
                undo=undo,
                actor="you",
            )
            return result

    return api
