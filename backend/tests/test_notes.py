import io
import zipfile

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from test_logs import active_goal
from test_mcp_tools import call, call_error, deep

from learning_tracker import svg
from learning_tracker.app import create_app
from learning_tracker.mcp_server import build_server

DIAGRAM = (
    '<svg viewBox="0 0 120 40" onload="alert(1)"><title>Bridge network</title><script>alert(1)</script>'
    '<rect width="50" height="30" fill="#5e6ad2"/><text x="5" y="20">container</text>'
    '<a href="javascript:alert(1)"><circle r="3"/></a><foreignObject><p>x</p></foreignObject></svg>'
)


def test_sanitizer_keeps_drawing_and_drops_active_content() -> None:
    clean = svg.sanitize(DIAGRAM)
    assert clean.startswith('<svg xmlns="http://www.w3.org/2000/svg"')
    assert "<rect" in clean and "container" in clean and "<title>Bridge network</title>" in clean
    for bad in ("script", "onload", "javascript", "foreignObject", "<a"):
        assert bad not in clean
    assert "url(#arrow)" in svg.sanitize('<svg><path d="M0 0" marker-end="url(#arrow)"/></svg>')
    assert "evil" not in svg.sanitize(
        '<svg><rect style="fill:url(https://evil/x)"/><use href="https://evil/a#b"/></svg>'
    )
    xxe = '<?xml version="1.0"?><!DOCTYPE s [<!ENTITY x SYSTEM "file:///etc/passwd">]><svg><text>&x;</text></svg>'
    assert "root:" not in svg.sanitize(xxe)
    with pytest.raises(svg.SvgError):
        svg.sanitize("<html><body/></html>")
    with pytest.raises(svg.SvgError):
        svg.sanitize("<svg><rect></svg>")


async def test_inline_svg_becomes_an_asset_and_notes_are_searchable() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        md = f"# Bridge\n\nUser-defined bridges give DNS by container name.\n\n{DIAGRAM}\n\n```bash\ndocker network create app\n```"
        result = await call(client, "upsert_note_sheet", {"topic_id": t["Bridge"], "markdown": md})
        assert result["path"] == "learn-docker/01-containers/networking--bridge.md"
        assert len(result["diagrams_saved"]) == 1 and result["diagrams_saved"][0].startswith(
            "assets/networking--bridge--diagram-"
        )

        saved = await call(client, "read_note_sheet", {"topic_id": t["Bridge"]})
        assert "<svg" not in saved and f"![Bridge network]({result['diagrams_saved'][0]})" in saved

        asset = await call(client, "save_note_asset", {"topic_id": t["Images"], "name": "Layer Stack", "svg": DIAGRAM})
        assert asset["path"] == "assets/images--layer-stack.svg"
        assert asset["markdown"] == "![Bridge network](assets/images--layer-stack.svg)"
        assert "Diagram refused" in await call_error(
            client, "save_note_asset", {"topic_id": t["Images"], "name": "x", "svg": "<div/>"}
        )
        await call(
            client,
            "upsert_note_sheet",
            {"topic_id": t["Images"], "markdown": f"Images are layers.\n\n{asset['markdown']}"},
        )

        hits = await call(client, "search_notes", {"query": "container names"})
        assert hits[0]["title"] == "Bridge" and "«container»" in hits[0]["snippet"]
        listed = await call(client, "list_note_sheets", {"goal_id": goal_id})
        assert [x["title"] for x in listed[0]["sheets"]] == ["Images", "Bridge"]
        assert listed[0]["sheets"][1]["subtopic"] is True

        await call(client, "upsert_note_sheet", {"topic_id": t["Bridge"], "markdown": md + "\n\nMore."})
        history = await call(client, "get_note_history", {"topic_id": t["Bridge"]})
        assert [h["message"] for h in history] == ["notes: Bridge", "notes: Bridge"]

        export = await call(client, "export_notes", {"goal_id": goal_id, "format": "md", "include_text": True})
        assert export["path"] == f"/api/goals/{goal_id}/notes/export.md"
        text = export["markdown"]
        assert text.startswith("# Learn Docker") and "## Containers" in text
        assert "### Images" in text and "#### Bridge" in text and "data:image/svg+xml;base64," in text
        assert "# docker network create app" not in text  # code untouched
        assert "docker network create app" in text
        pdf = await call(client, "export_notes", {"goal_id": goal_id, "format": "pdf"})
        assert pdf["path"] == f"/notes/print?goal={goal_id}"
        assert "format must be" in await call_error(client, "export_notes", {"goal_id": goal_id, "format": "docx"})


async def test_dashboard_notes_endpoints() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        await call(
            client, "upsert_note_sheet", {"topic_id": t["Bridge"], "markdown": f"# Bridge\n\nText.\n\n{DIAGRAM}"}
        )

    api = TestClient(create_app())
    detail = api.get(f"/api/notes/{t['Bridge']}").json()
    assert detail["dir"] == "learn-docker/01-containers" and detail["history"][0]["message"] == "notes: Bridge"
    image = detail["markdown"].split("](")[1].split(")")[0]
    res = api.get(f"/api/notes/assets/{detail['dir']}/{image}")
    assert res.status_code == 200 and res.headers["content-type"] == "image/svg+xml"
    assert "sandbox" in res.headers["content-security-policy"]
    assert api.get("/api/notes/assets/learn-docker/01-containers/networking--bridge.md").status_code == 404
    for probe in ("/api/notes/assets/../app.db", "/api/notes/assets/%2e%2e/app.db", "/api/notes/assets/..%2Fapp.db"):
        res = api.get(probe)
        assert res.status_code in (404, 422) and b"SQLite" not in res.content
    assert api.get(f"/api/notes/{t['Pods']}").status_code == 404

    md = api.get(f"/api/goals/{goal_id}/notes/export.md")
    assert md.headers["content-disposition"] == 'attachment; filename="learn-docker-notes.md"'
    zipped = zipfile.ZipFile(io.BytesIO(api.get(f"/api/goals/{goal_id}/notes/export.zip").content))
    names = zipped.namelist()
    assert "learn-docker/notes.md" in names and "learn-docker/01-containers/networking--bridge.md" in names
    assert any(n.endswith(".svg") for n in names)
    combined = zipped.read("learn-docker/notes.md").decode()
    assert "](01-containers/assets/networking--bridge--diagram-" in combined  # links work inside the zip

    printable = api.get(f"/api/goals/{goal_id}/notes/print").json()
    assert printable["sheets"][0]["title"] == "Bridge"
    assert api.get("/api/notes/search", params={"q": "text"}).json()[0]["topic_id"] == t["Bridge"]
    assert api.get("/api/notes/search", params={"q": "??"}).status_code == 422


def test_sheets_written_before_search_are_reindexed() -> None:
    from learning_tracker import config
    from learning_tracker.db import session_scope
    from learning_tracker.models import NoteSheet
    from learning_tracker.notes_repo import NotesRepo

    repo = NotesRepo(config.get_settings().notes_dir)
    repo.write("g/01-m/t.md", "old sheet about overlay networks", "notes: t")
    from learning_tracker import services

    with session_scope() as s:
        goal = services.create_goal(s, "G")
        services.set_goal_structure(
            s,
            goal.id or 0,
            [services.ModuleIn.model_validate(deep({"title": "M", "topics": [{"title": "T", "est_hours": 1}]}))],
        )
        topic_id = services.goal_tree(s, goal.id or 0)["modules"][0]["topics"][0]["id"]
        s.add(NoteSheet(topic_id=topic_id, path="g/01-m/t.md", title="T"))
    create_app()  # startup reindexes
    with session_scope() as s:
        from learning_tracker import notes

        assert notes.search_notes(s, "overlay")[0]["topic_id"] == topic_id
