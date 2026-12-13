"""REST for target dates and the roadmap timeline (see ``dates``).

The learner sets dates through the same service as the agent's ``set_target_dates``, recorded with
``actor="you"`` and an undo record.
"""

from typing import Any

from fastapi import APIRouter, HTTPException

from . import dates, services
from .db import session_scope


def _http(exc: services.DomainError) -> HTTPException:
    return HTTPException(status_code=404 if str(exc).startswith("No ") else 400, detail=str(exc))


def router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/goals/{goal_id}/timeline")
    def timeline(goal_id: int) -> dict[str, Any]:
        with session_scope() as s:
            try:
                return dates.timeline(s, goal_id)
            except services.DomainError as exc:
                raise _http(exc) from exc

    @api.put("/goals/{goal_id}/dates")
    def set_dates(goal_id: int, body: dates.DatesIn) -> dict[str, Any]:
        with session_scope() as s:
            try:
                result, undo = dates.set_dates(s, goal_id, body)
            except services.DomainError as exc:
                raise _http(exc) from exc
            services.record_action(
                s,
                "set_target_dates",
                f"You set {dates.summary(undo)} on '{result['title']}'",
                {"goal_id": goal_id},
                undo=undo,
                actor="you",
            )
            return result

    return api
