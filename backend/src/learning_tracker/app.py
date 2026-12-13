"""FastAPI app: REST + SSE for the dashboard, the MCP server at /mcp, and the built dashboard at /."""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import BaseModel
from sqlmodel import col, select
from sse_starlette.sse import EventSourceResponse

from . import (
    __version__,
    ai_plan,
    auth_api,
    calendar_api,
    dates_api,
    edit_api,
    focus_api,
    library_api,
    llm,
    progress,
    quiz_api,
    replan_api,
    review_api,
    revision,
    revision_api,
    services,
)
from . import notes as notes_svc
from . import undo as undo_svc
from .config import Settings, get_settings
from .db import session_scope
from .mcp_server import build_server
from .migrate import upgrade_to_head
from .models import ActionLog, BlockStatus, Recall, SuggestionStatus
from .notes_repo import CurrentNotesRepo, NotesRepo


class Decision(BaseModel):
    approve: bool
    note: str = ""


class GoalDeletion(BaseModel):
    confirm_title: str


class UndoRequest(BaseModel):
    action_id: int


class BlockChange(BaseModel):
    status: BlockStatus
    note: str | None = None
    # For a done revise block on a topic: how well the learner remembered it (records a revision).
    recall: Recall | None = None


def _attachment(filename: str) -> dict[str, str]:
    return {"Content-Disposition": f'attachment; filename="{filename}"'}


def _api_router() -> APIRouter:
    api = APIRouter(prefix="/api")
    notes_repo = CurrentNotesRepo()  # follows the account of each request

    def guard(fn: Any) -> Any:
        try:
            return fn()
        except services.DomainError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @api.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @api.get("/profile")
    def profile() -> dict[str, Any]:
        with session_scope() as s:
            return services.get_profile(s).model_dump(mode="json")

    @api.get("/goals")
    def goals() -> list[dict[str, Any]]:
        with session_scope() as s:
            return [services.progress_snapshot(s, g.id or 0) for g in services.list_goals(s)]

    @api.get("/goals/{goal_id}/tree")
    def tree(goal_id: int) -> dict[str, Any]:
        with session_scope() as s:
            return guard(lambda: services.goal_tree(s, goal_id, detail=True))

    @api.get("/goals/{goal_id}/snapshot")
    def snapshot(goal_id: int) -> dict[str, Any]:
        with session_scope() as s:
            return guard(lambda: services.progress_snapshot(s, goal_id))

    @api.get("/goals/{goal_id}/logs")
    def logs(goal_id: int, limit: int = 30) -> list[dict[str, Any]]:
        with session_scope() as s:
            return guard(lambda: services.list_logs(s, goal_id, limit))

    @api.get("/goals/{goal_id}/coverage")
    def coverage_history(goal_id: int, days: int = 90) -> list[dict[str, Any]]:
        with session_scope() as s:
            return guard(lambda: services.coverage_history(s, goal_id, days))

    @api.get("/goals/{goal_id}/plan")
    def plan(goal_id: int, day: date | None = None) -> dict[str, Any] | None:
        with session_scope() as s:
            return guard(lambda: services.get_plan(s, goal_id, day))

    @api.post("/plan-blocks/{block_id}")
    def tick_block(block_id: int, change: BlockChange) -> dict[str, Any]:
        """The one write the dashboard makes: the learner ticks or skips their own plan block."""
        with session_scope() as s:
            before = undo_svc.block_before(s, block_id)
            block = guard(lambda: services.update_plan_block(s, block_id, change.status, change.note))
            undo: dict[str, Any] | None = before
            summary = f"You marked '{block.title}' {change.status.value}"
            if change.recall is not None and change.status == BlockStatus.DONE and block.topic_id is not None:
                body = revision.RevisionIn(recall=change.recall, note=change.note or "")
                row, _sched = guard(lambda: revision.record(s, block.topic_id or 0, body, "you", block_id=block_id))
                undo = {"kind": "multi", "steps": [before, revision.undo_spec([row.id or 0])]} if before else None
                summary += f" and revised it ({row.recall})"
            services.record_action(s, "update_plan_block", summary, {"block_id": block_id}, undo=undo, actor="you")
            return {"id": block.id, "status": block.status, "note": block.note}

    @api.get("/llm")
    def llm_status() -> dict[str, Any]:
        """Whether a model API is set up for "Plan with AI"."""
        return llm.status()

    @api.get("/goals/{goal_id}/plan/ai")
    def plan_with_ai_status(goal_id: int) -> dict[str, Any] | None:
        """The latest Plan with AI job for this goal: running, done or failed (with the error)."""
        return ai_plan.job_status(goal_id)

    @api.post("/goals/{goal_id}/plan/ai", status_code=202)
    def plan_with_ai(goal_id: int, body: ai_plan.PlanRequest) -> dict[str, Any]:
        """The learner asks the configured model to plan today, the way an agent would.

        Starts a background job and returns at once; the plan arrives through /api/events.
        """
        try:
            return ai_plan.start_job(goal_id, body).as_dict()
        except (ai_plan.PlanExists, ai_plan.JobRunning) as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        except llm.LLMNotConfigured as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from exc
        except llm.LLMError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except services.DomainError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @api.post("/goals/{goal_id}/delete")
    def delete_goal(goal_id: int, body: GoalDeletion) -> dict[str, Any]:
        """The learner deletes their own goal, after typing its title to confirm."""
        with session_scope() as s:
            guard(lambda: services.get_goal(s, goal_id))
            try:
                result = notes_svc.delete_goal_with_notes(s, notes_repo, goal_id, body.confirm_title)
            except services.DomainError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            d = result["deleted"]
            services.record_action(
                s,
                "delete_goal",
                f"You deleted goal '{result['title']}' ({d['topics']} topics, {d['logs']} logs, "
                f"{d['notes']} note sheets)",
                result,
                undo=undo_svc.none("A deleted goal cannot be restored. Its notes are still in the notes git history."),
                actor="you",
            )
            return result

    @api.get("/skill.zip")
    def skill_zip() -> Response:
        """The agent skill as a zip, for clients that install skills from an upload."""
        import io
        import zipfile

        root = get_settings().skill_dir
        if not (root / "SKILL.md").is_file():
            raise HTTPException(status_code=404, detail="The skill is not installed on this server.")
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for path in sorted(root.rglob("*")):
                if path.is_file():
                    zf.write(path, f"learning-tracker/{path.relative_to(root).as_posix()}")
        return Response(buf.getvalue(), media_type="application/zip", headers=_attachment("learning-tracker-skill.zip"))

    @api.get("/goals/{goal_id}/resources")
    def goal_resources(goal_id: int) -> list[dict[str, Any]]:
        with session_scope() as s:
            return guard(lambda: services.list_resources(s, goal_id))

    @api.get("/goals/{goal_id}/notes")
    def goal_notes(goal_id: int) -> list[dict[str, Any]]:
        with session_scope() as s:
            return guard(lambda: notes_svc.list_note_sheets(s, goal_id))

    @api.get("/goals/{goal_id}/notes/print")
    def notes_print(goal_id: int) -> dict[str, Any]:
        with session_scope() as s:
            return guard(lambda: notes_svc.print_sheets(s, notes_repo, goal_id))

    @api.get("/goals/{goal_id}/notes/export.md")
    def notes_export_md(goal_id: int) -> Response:
        with session_scope() as s:
            slug = guard(lambda: services.get_goal(s, goal_id)).slug
            body = notes_svc.export_markdown(s, notes_repo, goal_id)
        return Response(body, media_type="text/markdown; charset=utf-8", headers=_attachment(f"{slug}-notes.md"))

    @api.get("/goals/{goal_id}/notes/export.zip")
    def notes_export_zip(goal_id: int) -> Response:
        with session_scope() as s:
            slug = guard(lambda: services.get_goal(s, goal_id)).slug
            body = notes_svc.export_zip(s, notes_repo, goal_id)
        return Response(body, media_type="application/zip", headers=_attachment(f"{slug}-notes.zip"))

    @api.get("/notes/search")
    def notes_search(q: str, goal_id: int | None = None) -> list[dict[str, Any]]:
        with session_scope() as s:
            try:
                return notes_svc.search_notes(s, q, goal_id)
            except services.DomainError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

    @api.get("/notes/assets/{rel_path:path}")
    def note_asset(rel_path: str) -> FileResponse:
        """Serves a sanitized diagram; the CSP keeps it inert even when opened directly."""
        path = guard(lambda: notes_svc.asset_path(notes_repo, rel_path))
        return FileResponse(
            path,
            media_type="image/svg+xml",
            headers={
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-cache",
            },
        )

    @api.get("/notes/{topic_id}")
    def note(topic_id: int) -> dict[str, Any]:
        with session_scope() as s:
            return guard(lambda: notes_svc.note_detail(s, notes_repo, topic_id))

    @api.get("/proposals")
    def proposals(goal_id: int | None = None, status: SuggestionStatus | None = None) -> list[dict[str, Any]]:
        with session_scope() as s:
            return guard(lambda: services.list_proposals(s, goal_id, status))

    @api.post("/proposals/{proposal_id}/resolve")
    def resolve(proposal_id: int, decision: Decision) -> dict[str, Any]:
        """The learner approves or rejects a proposal on the dashboard."""
        with session_scope() as s:
            try:
                proposal = services.resolve_proposal(s, proposal_id, decision.approve, decision.note)
            except services.DomainError as exc:
                code = 404 if "No proposal" in str(exc) else 409
                raise HTTPException(status_code=code, detail=str(exc)) from exc
            verb = (
                f"You approved '{proposal.title}' (v{proposal.goal_version})"
                if decision.approve
                else f"You rejected '{proposal.title}'"
            )
            services.record_action(
                s,
                "resolve_proposal",
                verb,
                {"proposal_id": proposal_id},
                undo=undo_svc.resolution(proposal),
                actor="you",
            )
            return services.proposal_dict(proposal)

    @api.get("/goals/{goal_id}/history")
    def history(goal_id: int) -> list[dict[str, Any]]:
        with session_scope() as s:
            return guard(lambda: services.goal_history(s, goal_id))

    @api.get("/actions")
    def actions(limit: int = 30) -> list[dict[str, Any]]:
        with session_scope() as s:
            rows = s.exec(select(ActionLog).order_by(col(ActionLog.id).desc()).limit(min(limit, 200))).all()
            return [undo_svc.action_dict(r) for r in rows]

    @api.get("/actions/undo")
    def undo_preview() -> dict[str, Any]:
        """What "Undo last change" would reverse, or why it cannot. Changes nothing."""
        with session_scope() as s:
            return undo_svc.preview(s)

    @api.post("/actions/undo")
    def undo_last(body: UndoRequest) -> dict[str, Any]:
        """The learner undoes the newest change. `action_id` must still be the newest one, so a change
        that arrived after the preview is never undone by mistake."""
        with session_scope() as s:
            target = undo_svc.preview(s)["action"]
            if target is None or target["id"] != body.action_id:
                raise HTTPException(
                    status_code=409, detail="Something changed since you looked. Check the newest change again."
                )
            try:
                result = undo_svc.undo_last(s, notes_repo)
            except services.DomainError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc
            services.record_action(
                s,
                undo_svc.UNDO_TOOL,
                f"You undid: {result['undone']['summary']}",
                {"action_id": result["undone"]["id"], "effect": result["effect"]},
                actor="you",
            )
            return result

    @api.get("/goals/{goal_id}/progress")
    def goal_progress(goal_id: int, days: int = 90) -> dict[str, Any]:
        with session_scope() as s:
            return guard(lambda: progress.progress_report(s, goal_id, days))

    @api.get("/events")
    async def events(request: Request) -> EventSourceResponse:
        """Emits ``change`` whenever any tool call commits (polls a revision counter)."""

        async def stream() -> AsyncIterator[dict[str, str]]:
            last = -1
            while not await request.is_disconnected():
                with session_scope() as s:
                    rev = services.current_revision(s)
                if rev != last:
                    last = rev
                    yield {"event": "change", "data": str(rev)}
                await asyncio.sleep(1)

        return EventSourceResponse(stream(), ping=15)

    return api


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    upgrade_to_head()
    repo = NotesRepo(settings.notes_dir)
    repo.ensure()
    with session_scope() as s:  # sheets written before note search existed
        notes_svc.reindex(s, repo)

    mcp = build_server()
    mcp_app = mcp.streamable_http_app(
        streamable_http_path="/",
        # Stateless: every request is authenticated and runs in its own account's data space.
        stateless_http=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True, allowed_hosts=settings.allowed_hosts
        ),
        host=settings.host,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        async with mcp.session_manager.run():
            yield

    app = FastAPI(title="Learning Tracker", version=__version__, lifespan=lifespan)
    app.include_router(auth_api.router())
    app.include_router(_api_router())
    app.include_router(edit_api.router())
    app.include_router(focus_api.router())
    app.include_router(review_api.router())
    app.include_router(revision_api.router())
    app.include_router(quiz_api.router())
    app.include_router(calendar_api.router())
    app.include_router(dates_api.router())
    app.include_router(replan_api.router())
    app.include_router(library_api.router())
    app.mount("/mcp", mcp_app)
    _mount_dashboard(app, settings.static_dir)
    app.add_middleware(auth_api.AuthMiddleware)
    return app


# MCP clients probe these (OAuth discovery) after a 401; the dashboard page would read as a reply.
NOT_DASHBOARD = (".well-known/", "api/", "mcp/")
OAUTH_PATHS = {"authorize", "token", "register"}


def _mount_dashboard(app: FastAPI, static_dir: Path | None) -> None:
    if not static_dir or not (static_dir / "index.html").exists():

        @app.get("/", include_in_schema=False)
        def no_dashboard() -> dict[str, str]:
            return {"detail": "Dashboard not built. Run `npm run build` in frontend/ or use Docker."}

        return

    if (static_dir / "assets").exists():
        app.mount("/assets", StaticFiles(directory=static_dir / "assets"), name="assets")
    index = static_dir / "index.html"

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith(NOT_DASHBOARD) or path in OAUTH_PATHS:
            raise HTTPException(status_code=404)
        candidate = (static_dir / path).resolve()
        if path and candidate.is_file() and static_dir.resolve() in candidate.parents:
            return FileResponse(candidate)
        return FileResponse(index)
