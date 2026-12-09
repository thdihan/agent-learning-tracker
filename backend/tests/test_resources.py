from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from fixtures_docs import make_epub, make_pdf
from mcp import Client
from test_mcp_tools import call, call_error, deep

from learning_tracker import ingest
from learning_tracker.app import create_app
from learning_tracker.mcp_server import build_server

LONG = "Layer caching speeds up builds when instructions that change rarely come first. " * 60


def drop(data_dir: Path, name: str, data: bytes) -> None:
    inbox = data_dir / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / name).write_bytes(data)


async def test_inbox_pdf_ingest_read_and_search(isolated_data_dir: Path) -> None:
    drop(
        isolated_data_dir,
        "docker.pdf",
        make_pdf(
            ["Preface", "Images are built from a Dockerfile.\n" + LONG[:900], LONG[:1500], "Volumes keep data."],
            bookmarks=[("Images", 1), ("Volumes", 3)],
        ),
    )
    drop(isolated_data_dir, "notes.exe", b"nope")
    async with Client(build_server()) as client:
        inbox = await call(client, "list_inbox")
        assert [(f["name"], f["resource_id"]) for f in inbox] == [("docker.pdf", None)]

        r = await call(client, "ingest_resource", {"source": "inbox:docker.pdf"})
        assert r["kind"] == "pdf" and r["title"] == "Docker Deep Dive" and r["words"] > 100
        assert [(s["index"], s["title"], s["ref"]) for s in r["outline"]] == [
            (0, "Front matter", "p. 1"),
            (1, "Images", "p. 2"),
            (2, "Volumes", "p. 4"),
        ]
        assert (await call(client, "list_inbox"))[0]["resource_id"] == r["id"]

        page = await call(client, "read_resource", {"resource_id": r["id"], "section": 1, "max_chars": 1000})
        assert page["text"].startswith("## Images (p. 2)")
        assert page["next_chunk"] is not None
        rest = await call(
            client, "read_resource", {"resource_id": r["id"], "from_chunk": page["next_chunk"], "max_chars": 40000}
        )
        assert "## Volumes (p. 4)" in rest["text"] and rest["next_chunk"] is None

        hits = await call(client, "search_resources", {"query": "volumes keep"})
        assert hits[0]["section_title"] == "Volumes" and hits[0]["ref"] == "p. 4"
        assert "[Volumes]" in hits[0]["snippet"]
        # stemming, and falling back to any word when no chunk has all of them
        assert (await call(client, "search_resources", {"query": "caches"}))[0]["section_title"] == "Images"
        assert await call(client, "search_resources", {"query": "volumes zebra"})

        again = await call(client, "ingest_resource", {"source": "inbox:docker.pdf", "title": "Docker book"})
        assert again["id"] == r["id"] and again["title"] == "Docker book"
        assert len(await call(client, "search_resources", {"query": "volumes keep"})) == 1  # old chunks replaced

        assert "No file named" in await call_error(client, "ingest_resource", {"source": "inbox:../app.db"})
        assert "No file named" in await call_error(client, "ingest_resource", {"source": "inbox:missing.pdf"})
        assert "add_text_resource" in await call_error(client, "ingest_resource", {"source": "/etc/passwd"})


async def test_sources_on_topics_show_in_tree_and_plan_candidates(isolated_data_dir: Path) -> None:
    drop(isolated_data_dir, "k8s.epub", make_epub([("Pods", "Pods wrap containers."), ("Services", "Stable IPs.")]))
    async with Client(build_server()) as client:
        book = await call(client, "ingest_resource", {"source": "inbox:k8s.epub"})
        syllabus = await call(
            client, "add_text_resource", {"title": "Course syllabus", "text": "# Week 1\nPods\n# Week 2\nServices"}
        )
        assert [s["title"] for s in syllabus["outline"]] == ["Week 1", "Week 2"]

        goal = await call(client, "create_goal", {"title": "Kubernetes"})
        await call(
            client, "link_resources_to_goal", {"goal_id": goal["id"], "resource_ids": [book["id"], syllabus["id"]]}
        )
        modules = deep(
            [
                {
                    "title": "Basics",
                    "topics": [
                        {
                            "title": "Pods",
                            "est_hours": 3,
                            "sources": [{"resource_id": book["id"], "section": 0, "note": "whole chapter"}],
                        },
                        {"title": "Services", "est_hours": 2, "sources": [{"resource_id": book["id"], "section": 1}]},
                    ],
                }
            ]
        )
        bad = [
            {
                "title": "M",
                "topics": [{"title": "T", "est_hours": 1, "sources": [{"resource_id": book["id"], "section": 9}]}],
            }
        ]
        assert "has no section 9" in await call_error(
            client, "set_goal_structure", {"goal_id": goal["id"], "modules": bad}
        )
        await call(client, "set_goal_structure", {"goal_id": goal["id"], "modules": modules})

        tree = await call(client, "get_goal_tree", {"goal_id": goal["id"]})
        src = tree["modules"][0]["topics"][0]["sources"][0]
        assert (src["title"], src["section_title"], src["note"]) == ("Kubernetes Basics", "Pods", "whole chapter")

        await call(client, "activate_goal", {"goal_id": goal["id"], "learner_approved": True})
        cands = await call(client, "get_plan_candidates", {"goal_id": goal["id"]})
        assert cands["candidates"][0]["sources"][0]["section_title"] == "Pods"

        scoped = await call(client, "search_resources", {"query": "pods", "goal_id": goal["id"]})
        assert {h["resource"] for h in scoped} == {"Kubernetes Basics", "Course syllabus"}
        only_book = await call(client, "search_resources", {"query": "pods", "resource_ids": [book["id"]]})
        assert {h["resource"] for h in only_book} == {"Kubernetes Basics"}

        listed = TestClient(create_app()).get(f"/api/goals/{goal['id']}/resources").json()
        assert {r["title"] for r in listed} == {"Kubernetes Basics", "Course syllabus"}


async def test_urls_youtube_and_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    html = (
        b"<html><head><title>Compose guide</title></head><body><article><h1>Compose guide</h1>"
        + (b"<p>Docker Compose describes multi-container apps in one YAML file and starts them together.</p>" * 5)
        + b"</article></body></html>"
    )
    monkeypatch.setattr(ingest, "fetch", lambda url, max_bytes, allow_private=False: (html, "text/html", url))
    monkeypatch.setattr(
        ingest,
        "extract_youtube",
        lambda vid, url, *_: ingest.Extracted(
            "video", f"YouTube video {vid}", [ingest.Section("From 0:00", "welcome to the course", 1, "0:00")]
        ),
    )
    async with Client(build_server()) as client:
        web = await call(client, "ingest_resource", {"source": "https://docs.example.com/compose"})
        assert web["kind"] == "web" and web["title"] == "Compose guide"
        video = await call(client, "ingest_resource", {"source": "https://youtu.be/xyz", "title": "Intro talk"})
        assert video["kind"] == "video" and video["title"] == "Intro talk" and video["outline"][0]["ref"] == "0:00"
        actions = await call(client, "get_action_log", {"limit": 1})
        assert actions[0]["summary"].startswith("Read video 'Intro talk'")

    monkeypatch.undo()
    async with Client(build_server()) as client:
        assert "private or local" in await call_error(client, "ingest_resource", {"source": "http://127.0.0.1:9/x"})
        assert "empty" in await call_error(client, "add_text_resource", {"title": "x", "text": "  "})
        assert "at least one word" in await call_error(client, "search_resources", {"query": "!!"})
