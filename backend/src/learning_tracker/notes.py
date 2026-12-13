"""Note sheets: one Markdown file per topic in the notes git repo, plus sanitized SVG diagrams.

Domain rules for notes live here (services.py was getting long); MCP tools and the REST API
call these like any service. The git repo is the source of truth; NoteSheet keeps a copy of
the text for search.
"""

import base64
import hashlib
import io
import re
import zipfile
from typing import Any

from sqlalchemy import text
from sqlmodel import Session, col, select

from . import svg
from .models import Goal, Module, NoteSheet, Topic, utcnow
from .notes_repo import NotesRepo, slugify
from .services import _TOKEN, DomainError, _live, clean_text, current_mastery, delete_goal, get_goal

_ASSET_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,60}$")
_TITLE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_FENCE = re.compile(r"^\s*(```|~~~)")
_HEADING = re.compile(r"^(#{1,6})(\s)")
_IMAGE = re.compile(r"!\[([^\]]*)\]\((assets/[^)\s]+\.svg)\)")


def _place(s: Session, topic_id: int) -> tuple[Topic, Module, Goal]:
    topic = s.get(Topic, topic_id)
    if topic is None:
        raise DomainError(f"No topic with id {topic_id}.")
    module = s.get(Module, topic.module_id)
    assert module is not None
    return topic, module, get_goal(s, module.goal_id)


def _module_dir(goal: Goal, module: Module) -> str:
    return f"{goal.slug}/{module.position + 1:02d}-{module.slug}"


def _clean_svg(raw: str) -> str:
    try:
        return svg.sanitize(raw)
    except svg.SvgError as exc:
        raise DomainError(f"Diagram refused: {exc}") from exc


def _asset(topic: Topic, name: str) -> tuple[str, str]:
    """File name inside the module's assets folder, and its Markdown-relative path."""
    filename = f"{topic.slug}--{name}.svg"
    return filename, f"assets/{filename}"


def write_note_sheet(s: Session, repo: NotesRepo, topic_id: int, markdown: str) -> dict[str, Any]:
    """Replace a topic's sheet. Inline <svg> blocks are sanitized, saved as assets and linked as images."""
    topic, module, goal = _place(s, topic_id)
    if not markdown.strip():
        raise DomainError("The note is empty.")
    base = _module_dir(goal, module)
    body, inline = svg.extract_inline(markdown)
    files: dict[str, str] = {}
    saved: list[str] = []
    for i, raw in enumerate(inline):
        cleaned = _clean_svg(raw)
        digest = hashlib.sha1(cleaned.encode()).hexdigest()[:8]
        filename, rel = _asset(topic, f"diagram-{digest}")
        files[f"{base}/assets/{filename}"] = cleaned
        title = _TITLE.search(cleaned)
        alt = " ".join(title.group(1).split()) if title else "Diagram"
        body = body.replace(f"\x00svg{i}\x00", f"![{alt}]({rel})")
        saved.append(rel)
    rel_path = f"{base}/{topic.slug}.md"
    files[rel_path] = body
    sha = repo.write_many(files, f"notes: {topic.title}")

    sheet = s.exec(select(NoteSheet).where(NoteSheet.topic_id == topic_id)).first()
    if sheet is None:
        sheet = NoteSheet(topic_id=topic_id, path=rel_path, title=topic.title)
    sheet.path, sheet.title, sheet.last_commit, sheet.updated_at = rel_path, topic.title, sha, utcnow()
    sheet.body, sheet.words = body, len(body.split())
    s.add(sheet)
    s.flush()
    return {"topic_id": topic_id, "path": rel_path, "commit": sha, "words": sheet.words, "diagrams_saved": saved}


def save_note_asset(s: Session, repo: NotesRepo, topic_id: int, name: str, svg_text: str) -> dict[str, Any]:
    """Save a sanitized SVG diagram next to a topic's sheet. Returns the Markdown to embed it."""
    topic, module, goal = _place(s, topic_id)
    name = slugify(name)
    if not _ASSET_NAME.match(name):
        raise DomainError("name must be a short slug such as 'bridge-network'.")
    cleaned = _clean_svg(svg_text)
    filename, rel = _asset(topic, name)
    sha = repo.write(
        f"{_module_dir(goal, module)}/assets/{filename}", cleaned, f"notes: diagram {name} for {topic.title}"
    )
    title = _TITLE.search(cleaned)
    alt = " ".join(title.group(1).split()) if title else name.replace("-", " ")
    return {"path": rel, "commit": sha, "markdown": f"![{alt}]({rel})"}


def read_note(s: Session, repo: NotesRepo, topic_id: int) -> str:
    sheet = s.exec(select(NoteSheet).where(NoteSheet.topic_id == topic_id)).first()
    return repo.read(sheet.path) if sheet else ""


def note_detail(s: Session, repo: NotesRepo, topic_id: int) -> dict[str, Any]:
    topic, module, goal = _place(s, topic_id)
    sheet = s.exec(select(NoteSheet).where(NoteSheet.topic_id == topic_id)).first()
    if sheet is None:
        raise DomainError(f"'{topic.title}' has no notes yet.")
    from . import checks

    state = checks.current(s, [topic_id])[topic_id]
    return {
        "topic_id": topic_id,
        "title": topic.title,
        "goal_id": goal.id,
        "module": module.title,
        "path": sheet.path,
        "dir": sheet.path.rsplit("/", 1)[0],
        "markdown": repo.read(sheet.path),
        "words": sheet.words,
        "updated_at": sheet.updated_at.isoformat(),
        "history": repo.history(sheet.path, limit=10),
        # What is still open on the roadmap for this topic, so the sheet needs no to-do list of its own.
        "mastery": int(current_mastery(s, [topic_id])[topic_id]),
        "open_concepts": checks.open_items(topic, state, "concept"),
        "open_outcomes": checks.open_items(topic, state, "outcome"),
        # Every concept and outcome, for tying quiz questions to them.
        "concepts": [clean_text(x) for x in topic.concepts],
        "outcomes": [clean_text(x) for x in topic.outcomes],
    }


def _ordered_sheets(s: Session, goal_id: int) -> list[tuple[Module, Topic | None, NoteSheet]]:
    """A goal's sheets in roadmap order (module, then its sections and topics, depth first)."""
    get_goal(s, goal_id)
    modules = s.exec(
        select(Module).where(Module.goal_id == goal_id, col(Module.removed).is_(False)).order_by(col(Module.position))
    ).all()
    topics = _live(list(s.exec(select(Topic).join(Module).where(Module.goal_id == goal_id)).all()))
    sheets = {
        n.topic_id: n
        for n in s.exec(select(NoteSheet).where(col(NoteSheet.topic_id).in_([t.id for t in topics]))).all()
    }
    out = []
    for m in modules:

        def walk(parent_id: int | None, m: Module = m) -> None:
            kids = sorted(
                (t for t in topics if t.module_id == m.id and t.parent_id == parent_id), key=lambda t: t.position
            )
            for node in kids:
                if node.id in sheets:
                    out.append((m, node, sheets[node.id]))
                walk(node.id)

        walk(None)
    return out


def list_note_sheets(s: Session, goal_id: int) -> list[dict[str, Any]]:
    """Modules with the topics that have notes, in roadmap order."""
    grouped: dict[int, dict[str, Any]] = {}
    for m, t, sheet in _ordered_sheets(s, goal_id):
        entry = grouped.setdefault(m.id or 0, {"module_id": m.id, "module": m.title, "sheets": []})
        entry["sheets"].append(
            {
                "topic_id": t.id if t else None,
                "title": sheet.title,
                "subtopic": bool(t and t.parent_id),
                "words": sheet.words,
                "updated_at": sheet.updated_at.isoformat(),
            }
        )
    return list(grouped.values())


def search_notes(s: Session, query: str, goal_id: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
    tokens = _TOKEN.findall(query)
    if not tokens:
        raise DomainError("Search needs at least one word.")
    quoted = ['"' + tok.replace('"', "") + '"' for tok in tokens[:12]]
    params: dict[str, Any] = {"limit": max(1, min(limit, 50))}
    scope = ""
    if goal_id is not None:
        get_goal(s, goal_id)
        scope = " AND m.goal_id = :goal_id"
        params["goal_id"] = goal_id
    sql = text(
        "SELECT n.topic_id, n.title, m.title, snippet(notesheet_fts, 1, '«', '»', ' … ', 20) "
        "FROM notesheet_fts JOIN notesheet n ON n.id = notesheet_fts.rowid "
        "JOIN topic t ON t.id = n.topic_id JOIN module m ON m.id = t.module_id "
        f"WHERE notesheet_fts MATCH :q AND t.removed = 0{scope} ORDER BY bm25(notesheet_fts, 3.0, 1.0) LIMIT :limit"
    )
    rows = s.connection().execute(sql, {**params, "q": " ".join(quoted)}).all()
    if not rows and len(quoted) > 1:
        rows = s.connection().execute(sql, {**params, "q": " OR ".join(quoted)}).all()
    return [{"topic_id": r[0], "title": r[1], "module": r[2], "snippet": r[3]} for r in rows]


# --- export -----------------------------------------------------------------


def _demote(markdown: str, by: int) -> str:
    """Push every heading down `by` levels (outside code fences), so sheets nest under module headings."""
    out, fenced = [], False
    for line in markdown.splitlines():
        if _FENCE.match(line):
            fenced = not fenced
        elif not fenced and (m := _HEADING.match(line)):
            line = "#" * min(6, len(m.group(1)) + by) + line[len(m.group(1)) :]
        out.append(line)
    return "\n".join(out)


def _starts_with_title(markdown: str, title: str) -> bool:
    first = next((ln for ln in markdown.splitlines() if ln.strip()), "")
    return first.startswith("# ") and first[2:].strip().lower() == title.strip().lower()


def export_markdown(s: Session, repo: NotesRepo, goal_id: int, embed_images: bool = True) -> str:
    """All of a goal's sheets as one Markdown document in roadmap order.

    embed_images: inline SVG diagrams as data URIs so the file stands alone; otherwise links
    point at the files inside an exported zip.
    """
    goal = get_goal(s, goal_id)
    parts = [f"# {goal.title}", ""]
    if goal.description:
        parts += [goal.description, ""]
    current = None
    for m, t, sheet in _ordered_sheets(s, goal_id):
        if m.id != current:
            parts += [f"## {m.title}", ""]
            current = m.id
        body = repo.read(sheet.path)
        module_dir = sheet.path.rsplit("/", 1)[0]

        def image(match: re.Match[str], module_dir: str = module_dir) -> str:
            alt, rel = match.group(1), match.group(2)
            if not embed_images:
                return f"![{alt}]({module_dir.split('/', 1)[1]}/{rel})"
            try:
                data = repo.resolve(f"{module_dir}/{rel}").read_bytes()
            except (OSError, ValueError):
                return match.group(0)
            return f"![{alt}](data:image/svg+xml;base64,{base64.b64encode(data).decode()})"

        body = _IMAGE.sub(image, body)
        level = 3 if not (t and t.parent_id) else 4
        if _starts_with_title(body, sheet.title):
            body = _demote(body, level - 1)  # its own "# Title" becomes the topic heading
        else:
            parts += [f"{'#' * level} {sheet.title}", ""]
            body = _demote(body, level)
        parts += [body.strip(), ""]
    if current is None:
        parts += ["_No notes yet._", ""]
    return "\n".join(parts)


def export_zip(s: Session, repo: NotesRepo, goal_id: int) -> bytes:
    """The goal's notes folder (sheets and diagrams) plus one combined notes.md."""
    goal = get_goal(s, goal_id)
    root = repo.resolve(goal.slug) if (repo.root / goal.slug).exists() else None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(f"{goal.slug}/notes.md", export_markdown(s, repo, goal_id, embed_images=False))
        if root is not None:
            for path in sorted(root.rglob("*")):
                if path.is_file() and path.suffix in (".md", ".svg"):
                    zf.write(path, f"{goal.slug}/{path.relative_to(root).as_posix()}")
    return buf.getvalue()


def print_sheets(s: Session, repo: NotesRepo, goal_id: int) -> dict[str, Any]:
    """Everything the print view needs: the goal and its sheets in order, with their folders for images."""
    goal = get_goal(s, goal_id)
    return {
        "goal_id": goal_id,
        "title": goal.title,
        "description": goal.description,
        "sheets": [
            {
                "topic_id": t.id if t else None,
                "module": m.title,
                "title": sheet.title,
                "subtopic": bool(t and t.parent_id),
                "dir": sheet.path.rsplit("/", 1)[0],
                "markdown": repo.read(sheet.path),
            }
            for m, t, sheet in _ordered_sheets(s, goal_id)
        ],
    }


def asset_path(repo: NotesRepo, rel_path: str) -> Any:
    """A diagram file inside the notes repo, refusing anything that is not an .svg there."""
    try:
        path = repo.resolve(rel_path)
    except ValueError as exc:
        raise DomainError("No such diagram.") from exc
    if path.suffix != ".svg" or not path.is_file():
        raise DomainError("No such diagram.")
    return path


def sync_sheet(s: Session, repo: NotesRepo, topic_id: int) -> None:
    """Bring a topic's database row in line with its file after the repo changed underneath it."""
    sheet = s.exec(select(NoteSheet).where(NoteSheet.topic_id == topic_id)).first()
    if sheet is None:
        return
    try:
        body = repo.read(sheet.path)
    except (OSError, ValueError):
        s.delete(sheet)
        return
    sheet.body, sheet.words, sheet.last_commit, sheet.updated_at = body, len(body.split()), repo.head(), utcnow()
    s.add(sheet)


def reindex(s: Session, repo: NotesRepo) -> int:
    """Fill the search copy for sheets written before notes were indexed. Returns how many."""
    n = 0
    for sheet in s.exec(select(NoteSheet).where(NoteSheet.body == "")).all():
        try:
            body = repo.read(sheet.path)
        except (OSError, ValueError):
            continue
        sheet.body, sheet.words = body, len(body.split())
        s.add(sheet)
        n += 1
    return n


def delete_goal_with_notes(s: Session, repo: NotesRepo, goal_id: int, confirm_title: str) -> dict[str, Any]:
    """Delete a goal and its data (services.delete_goal), then its notes folder as one commit.

    confirm_title must match the goal's title, so a wrong id cannot delete the wrong goal.
    """
    goal = get_goal(s, goal_id)
    if " ".join(confirm_title.split()).lower() != " ".join(goal.title.split()).lower():
        raise DomainError(f"confirm_title must be the goal's title, '{goal.title}'. Nothing was deleted.")
    result = delete_goal(s, goal_id)
    result["notes_commit"] = repo.remove_tree(result["slug"], f"notes: delete goal {result['title']}")
    return result
