"""REST endpoints for weekly reviews (see ``review``).

The learner's edits go through the same service as the agent's tool, with
``record_action(..., actor="you")`` and an undo record, so the dashboard refreshes and the save
can be undone. For the learner an empty summary or no next actions is a warning, not a refusal.
"""

from datetime import date
from typing import Any

from fastapi import APIRouter, HTTPException

from . import review, services
from .db import session_scope


def _http(exc: services.DomainError) -> HTTPException:
    return HTTPException(status_code=404 if str(exc).startswith("No ") else 400, detail=str(exc))


def router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/goals/{goal_id}/review")
    def get_review(goal_id: int, week: date | None = None) -> dict[str, Any]:
        with session_scope() as s:
            try:
                return review.review_dict(s, goal_id, week)
            except services.DomainError as exc:
                raise _http(exc) from exc

    @api.put("/goals/{goal_id}/review/{week}")
    def save_review(goal_id: int, week: date, body: review.ReviewIn) -> dict[str, Any]:
        with session_scope() as s:
            try:
                undo = review.before(s, goal_id, week)
                row, warnings = review.save(s, goal_id, week, body, actor="you")
            except services.DomainError as exc:
                raise _http(exc) from exc
            services.record_action(
                s,
                "save_weekly_review",
                f"You saved the weekly review of {row.week_start.isoformat()}",
                {"goal_id": goal_id, "week_start": row.week_start.isoformat()},
                undo=undo,
                actor="you",
            )
            return review.review_dict(s, goal_id, row.week_start) | {"warnings": warnings}

    return api
