"""REST endpoints for spaced revision (see ``revision``).

The learner records revisions through the same service as the agent's tool, with
``record_action(..., actor="you")`` and an undo record.
"""

from typing import Any

from fastapi import APIRouter, HTTPException

from . import revision, services
from .db import session_scope


def _http(exc: services.DomainError) -> HTTPException:
    return HTTPException(status_code=404 if str(exc).startswith("No ") else 400, detail=str(exc))


def router() -> APIRouter:
    api = APIRouter(prefix="/api")

    @api.get("/revisions")
    def revision_queue(goal_id: int | None = None) -> dict[str, Any]:
        with session_scope() as s:
            try:
                return revision.queue(s, goal_id)
            except services.DomainError as exc:
                raise _http(exc) from exc

    @api.post("/topics/{topic_id}/revisions")
    def record_revision(topic_id: int, body: revision.RevisionIn) -> dict[str, Any]:
        with session_scope() as s:
            try:
                row, sched = revision.record(s, topic_id, body, actor="you")
            except services.DomainError as exc:
                raise _http(exc) from exc
            topic = s.get(revision.Topic, topic_id)
            services.record_action(
                s,
                "record_revision",
                f"You revised '{topic.title if topic else topic_id}' ({row.recall})",
                {"topic_id": topic_id, "revision_id": row.id},
                undo=revision.undo_spec([row.id or 0]),
                actor="you",
            )
            return {"revision_id": row.id, "schedule": sched}

    return api
