"""REST endpoints for the learner's own resources and notes: what agents do with ingest_resource,
add_text_resource, link_resources_to_goal, upsert_note_sheet and save_note_asset.

Uploaded files are untrusted: the type must match both the file name and the file's first bytes,
the size is capped (LT_MAX_RESOURCE_MB), and the file is saved into the inbox under a safe name
before it is read, exactly as if the learner had dropped it there. SVGs go through svg.sanitize
(inside notes.save_note_asset), as an agent's do.
"""

import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session

from . import notes as notes_svc
from . import services
from . import undo as undo_svc
from .config import current_settings
from .db import session_scope
from .ingest import FILE_KINDS, Extracted, sections_from_markdown
from .notes_repo import CurrentNotesRepo
from .services import Text

# What a file of each kind must start with. Text kinds have no signature, but must decode as UTF-8.
SIGNATURES = {"pdf": (b"%PDF-",), "epub": (b"PK\x03\x04",)}


class LinkIn(BaseModel):
    url: str = Field(min_length=1)
    goal_id: int | None = None
    title: Text = ""


class TextIn(BaseModel):
    title: Text = Field(min_length=1)
    text: Text = Field(min_length=1)
    goal_id: int | None = None


class GoalLink(BaseModel):
    goal_id: int | None


class SheetIn(BaseModel):
    markdown: str


class AssetIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    svg: str = Field(min_length=1, max_length=2_000_000)


def _refuse(exc: services.DomainError) -> HTTPException:
    return HTTPException(status_code=404 if str(exc).startswith("No ") else 400, detail=str(exc))


def safe_name(name: str) -> str:
    """A file name that stays inside the inbox: letters, digits, dot, dash and underscore."""
    stem, dot, ext = name.rpartition(".")
    stem = re.sub(r"[^A-Za-z0-9_-]+", "-", stem if dot else name).strip("-")[:80] or "upload"
    return f"{stem}.{ext.lower()}" if dot else stem


def check_upload(name: str, data: bytes) -> str:
    """The file's kind, when its name and its first bytes agree on one we can read."""
    suffix = "." + name.rpartition(".")[2].lower() if "." in name else ""
    kind = FILE_KINDS.get(suffix)
    if kind is None:
        raise services.DomainError("Upload a PDF, EPUB, Markdown, text or HTML file.")
    if not data:
        raise services.DomainError("The file is empty.")
    if kind in SIGNATURES and not data.startswith(SIGNATURES[kind]):
        raise services.DomainError(f"{name} does not look like a {kind.upper()} file.")
    if kind not in SIGNATURES:
        try:
            data.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise services.DomainError(f"{name} is not a UTF-8 text file.") from exc
    return kind


def router() -> APIRouter:
    api = APIRouter(prefix="/api")
    settings = current_settings  # follows the account of each request
    notes = CurrentNotesRepo()

    def store(extracted: Any, location: str, goal_id: int | None, title: str, tool: str, verb: str) -> dict[str, Any]:
        with session_scope() as s:
            try:
                before = undo_svc.resource_before(s, location)
                resource = services.store_resource(s, extracted, location, goal_id, title)
            except services.DomainError as exc:
                raise _refuse(exc) from exc
            services.record_action(
                s,
                tool,
                f"You {verb} {resource.kind} '{resource.title}' ({resource.words:,} words)",
                {"resource_id": resource.id, "location": location},
                undo=before or {"kind": "resource", "resource_id": resource.id},
                actor="you",
            )
            return services.resource_dict(resource)

    @api.get("/resources")
    def all_resources() -> list[dict[str, Any]]:
        """Every resource in the library, for linking one to a goal."""
        with session_scope() as s:
            return services.list_resources(s)

    @api.post("/resources/link")
    def add_link(body: LinkIn) -> dict[str, Any]:
        """Read a web page, PDF, EPUB or YouTube transcript from a link. Runs in a worker thread."""
        try:
            extracted, location = services.extract_source(
                body.url, settings.inbox_dir, settings.max_resource_mb * 1_000_000, settings.allow_private_urls
            )
        except services.DomainError as exc:
            raise _refuse(exc) from exc
        return store(extracted, location, body.goal_id, body.title, "ingest_resource", "added")

    @api.post("/resources/text")
    def add_text(body: TextIn) -> dict[str, Any]:
        extracted = Extracted(kind="text", title=body.title, sections=sections_from_markdown(body.text, body.title))
        return store(extracted, "", body.goal_id, body.title, "add_text_resource", "pasted")

    @api.post("/resources/upload")
    async def upload(request: Request, name: str, goal_id: int | None = None, title: str = "") -> dict[str, Any]:
        """The file is the raw request body; its name comes in the query."""
        limit = settings.max_resource_mb * 1_000_000
        data = bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data) > limit:
                raise HTTPException(status_code=413, detail=f"The file is larger than {settings.max_resource_mb} MB.")
        try:
            check_upload(name, bytes(data))
        except services.DomainError as exc:
            raise _refuse(exc) from exc
        inbox = settings.inbox_dir
        inbox.mkdir(parents=True, exist_ok=True)
        fname = safe_name(name)
        stem, _, ext = fname.rpartition(".")
        n = 2
        while (inbox / fname).exists():
            fname, n = f"{stem}-{n}.{ext}", n + 1
        path = inbox / fname
        path.write_bytes(bytes(data))
        try:
            extracted, location = services.extract_source(f"inbox:{fname}", inbox, limit, False)
        except services.DomainError as exc:
            path.unlink(missing_ok=True)
            raise _refuse(exc) from exc
        return store(extracted, location, goal_id, title, "ingest_resource", "uploaded")

    @api.post("/resources/{resource_id}/goal")
    def set_goal(resource_id: int, body: GoalLink) -> dict[str, Any]:
        """Link a resource to a goal, or unlink it (goal_id null). It stays in the library."""
        with session_scope() as s:
            try:
                before = undo_svc.links_before(s, [resource_id])
                resource = services.get_resource(s, resource_id)
                if body.goal_id is not None:
                    services.get_goal(s, body.goal_id)
            except services.DomainError as exc:
                raise _refuse(exc) from exc
            resource.goal_id = body.goal_id
            s.add(resource)
            verb = "linked" if body.goal_id is not None else "unlinked"
            services.record_action(
                s,
                "link_resources_to_goal",
                f"You {verb} '{resource.title}'",
                {"resource_id": resource_id, "goal_id": body.goal_id},
                undo=before,
                actor="you",
            )
            return services.resource_dict(resource)

    @api.put("/notes/{topic_id}")
    def write_sheet(topic_id: int, body: SheetIn) -> dict[str, Any]:
        with session_scope() as s:
            head = notes.head()
            try:
                result = notes_svc.write_note_sheet(s, notes, topic_id, body.markdown)
            except services.DomainError as exc:
                raise _refuse(exc) from exc
            services.record_action(
                s,
                "upsert_note_sheet",
                f"You wrote notes for '{services_title(s, topic_id)}' ({result['words']:,} words)",
                {"topic_id": topic_id, "path": result["path"]},
                undo=undo_svc.notes_change(head, result["commit"], topic_id),
                actor="you",
            )
            return result

    @api.post("/notes/{topic_id}/assets")
    def save_asset(topic_id: int, body: AssetIn) -> dict[str, Any]:
        with session_scope() as s:
            head = notes.head()
            try:
                result = notes_svc.save_note_asset(s, notes, topic_id, body.name, body.svg)
            except (services.DomainError, ValueError) as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            services.record_action(
                s,
                "save_note_asset",
                f"You added diagram '{body.name}' to '{services_title(s, topic_id)}'",
                {"topic_id": topic_id, "path": result["path"]},
                undo=undo_svc.notes_change(head, result["commit"], topic_id),
                actor="you",
            )
            return result

    return api


def services_title(s: Session, topic_id: int) -> str:
    from .models import Topic

    topic = s.get(Topic, topic_id)
    return topic.title if topic else f"topic {topic_id}"
