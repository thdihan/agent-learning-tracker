"""REST endpoints for quizzes (see ``quiz``).

The learner writes, edits, removes and takes quizzes through the same service as the agent's
tools, with ``record_action(..., actor="you")`` and an undo record. "Generate with AI" writes one
through the model API (``llm.py``), recorded with actor "ai".
"""

from typing import Any

from fastapi import APIRouter, HTTPException

from . import llm, quiz, services
from . import notes as notes_svc
from .config import get_settings
from .db import session_scope
from .notes_repo import CurrentNotesRepo


def _http(exc: services.DomainError) -> HTTPException:
    return HTTPException(status_code=404 if str(exc).startswith("No ") else 400, detail=str(exc))


def router() -> APIRouter:
    api = APIRouter(prefix="/api")
    repo = CurrentNotesRepo()  # follows the account of each request

    @api.get("/quizzes")
    def list_quizzes(goal_id: int | None = None, topic_id: int | None = None) -> list[dict[str, Any]]:
        with session_scope() as s:
            try:
                return quiz.list_quizzes(s, goal_id, topic_id)
            except services.DomainError as exc:
                raise _http(exc) from exc

    @api.get("/quizzes/{quiz_id}")
    def get_quiz(quiz_id: int, with_key: bool = False) -> dict[str, Any]:
        with session_scope() as s:
            try:
                return quiz.quiz_dict(s, quiz.get_quiz(s, quiz_id), with_key=with_key)
            except services.DomainError as exc:
                raise _http(exc) from exc

    @api.post("/topics/{topic_id}/quizzes")
    def create_quiz(topic_id: int, body: quiz.QuizIn) -> dict[str, Any]:
        with session_scope() as s:
            try:
                row, warnings = quiz.create(s, topic_id, body, actor="you")
            except services.DomainError as exc:
                raise _http(exc) from exc
            services.record_action(
                s,
                "create_quiz",
                f"You wrote '{row.title}' ({len(row.questions)} questions)",
                {"quiz_id": row.id, "topic_id": topic_id},
                undo=quiz.undo_new(row),
                actor="you",
            )
            return quiz.quiz_dict(s, row) | {"warnings": warnings}

    @api.put("/quizzes/{quiz_id}")
    def edit_quiz(quiz_id: int, body: quiz.QuizIn) -> dict[str, Any]:
        with session_scope() as s:
            try:
                row, warnings, before = quiz.update(s, quiz_id, body, actor="you")
            except services.DomainError as exc:
                raise _http(exc) from exc
            services.record_action(
                s, "edit_quiz", f"You edited '{row.title}'", {"quiz_id": quiz_id}, undo=before, actor="you"
            )
            return quiz.quiz_dict(s, row) | {"warnings": warnings}

    @api.delete("/quizzes/{quiz_id}")
    def remove_quiz(quiz_id: int) -> dict[str, Any]:
        with session_scope() as s:
            try:
                row, before = quiz.remove(s, quiz_id)
            except services.DomainError as exc:
                raise _http(exc) from exc
            services.record_action(
                s, "remove_quiz", f"You removed '{row.title}'", {"quiz_id": quiz_id}, undo=before, actor="you"
            )
            return {"removed": quiz_id}

    @api.post("/quizzes/{quiz_id}/attempts")
    def take_quiz(quiz_id: int, body: quiz.AttemptIn) -> dict[str, Any]:
        with session_scope() as s:
            try:
                result, undo = quiz.attempt(s, quiz_id, body, actor="you")
            except services.DomainError as exc:
                raise _http(exc) from exc
            services.record_action(
                s,
                "record_quiz_attempt",
                f"You took '{quiz.get_quiz(s, quiz_id).title}': {result['score_pct']}%",
                {"quiz_id": quiz_id, "attempt_id": result["attempt_id"]},
                undo=undo,
                actor="you",
            )
            return result

    @api.post("/topics/{topic_id}/quizzes/ai")
    def generate_quiz(topic_id: int) -> dict[str, Any]:
        settings = get_settings()
        if not settings.llm_base_url:
            raise HTTPException(status_code=503, detail=llm.NOT_CONFIGURED)
        with session_scope() as s:
            notes_md = notes_svc.read_note(s, repo, topic_id)
        try:
            return quiz.generate(topic_id, notes_md, settings.llm_model)
        except services.DomainError as exc:
            raise _http(exc) from exc
        except llm.LLMError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

    return api
