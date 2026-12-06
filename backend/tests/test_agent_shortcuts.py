"""One-call tools that save agents from chaining many calls for one job."""

from pathlib import Path

from mcp import Client
from test_logs import active_goal, match
from test_mcp_tools import ROADMAP, call, call_error

from learning_tracker.mcp_server import build_server


async def test_overview_gives_the_whole_context(isolated_data_dir: Path) -> None:
    (isolated_data_dir / "inbox").mkdir(parents=True, exist_ok=True)
    (isolated_data_dir / "inbox" / "notes.md").write_text("# Pods\n\nA pod runs containers.")
    async with Client(build_server()) as client:
        empty = await call(client, "get_overview")
        assert empty["goals"] == [] and empty["inbox_waiting"] == ["inbox:notes.md"]
        assert "UTC" in empty["profile_hint"]
        goal_id, _ = await active_goal(client)
        overview = await call(client, "get_overview")
        goal = overview["goals"][0]
        assert goal["id"] == goal_id and goal["status"] == "active" and goal["plan_today"] is None
        assert goal["hours_total"] == 16 and overview["recent_changes"][0].startswith("Activated")


async def test_draft_roadmap_in_one_call_then_revise_and_undo(isolated_data_dir: Path) -> None:
    (isolated_data_dir / "inbox").mkdir(parents=True, exist_ok=True)
    (isolated_data_dir / "inbox" / "k8s.md").write_text("# Pods\n\ntext\n\n# Services\n\nmore")
    async with Client(build_server()) as client:
        batch = await call(client, "ingest_resources", {"sources": ["inbox:*", "inbox:missing.pdf"]})
        assert len(batch["read"]) == 1
        assert batch["failed"][0]["source"] == "inbox:missing.pdf"
        rid = batch["read"][0]["id"]

        draft = await call(
            client,
            "draft_roadmap",
            {"title": "Learn Docker", "modules": ROADMAP, "resource_ids": [rid], "hours_per_week": 6},
        )
        assert draft["gaps"] == [] and "1. Containers" in draft["outline"] and "Bridge (2 h)" in draft["outline"]
        goal_id = draft["goal_id"]
        assert (await call(client, "list_resources", {"goal_id": goal_id}))[0]["id"] == rid

        revised = await call(
            client, "draft_roadmap", {"goal_id": goal_id, "title": "Learn Docker", "modules": ROADMAP[:1]}
        )
        assert revised["modules"] == 1
        await call(client, "undo_last_action", {"confirm": True})  # back to two modules
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert len(tree["modules"]) == 2
        await call(client, "undo_last_action", {"confirm": True})  # the whole draft goes
        assert await call(client, "list_goals") == []
        assert (await call(client, "list_resources", {}))[0]["goal_id"] is None

        goal_id, _ = await active_goal(client)
        msg = await call_error(client, "draft_roadmap", {"goal_id": goal_id, "title": "x", "modules": ROADMAP})
        assert "propose_goal_change" in msg


async def test_log_and_match_in_one_call() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        result = await call(
            client,
            "submit_log",
            {"goal_id": goal_id, "raw_text": "Read about images", "hours": 1, "matches": [match(t["Images"], 1)]},
        )
        assert result["coverage_after"] == 7.5 and len(result["applied"]) == 1
        low = match(t["Pods"], 1) | {"confidence": 0.4}
        error = await call_error(client, "submit_log", {"goal_id": goal_id, "raw_text": "pods?", "matches": [low]})
        assert "confirm" in error
        assert len(await call(client, "list_logs", {"goal_id": goal_id})) == 1  # the refused log was not stored
        await call(client, "undo_last_action", {"confirm": True})
        assert await call(client, "list_logs", {"goal_id": goal_id}) == []
        assert (await call(client, "get_progress_snapshot", {"goal_id": goal_id}))["coverage_pct"] == 0


async def test_skill_is_served_as_resources_and_zip() -> None:
    import io
    import zipfile

    from fastapi.testclient import TestClient

    from learning_tracker.app import create_app

    async with Client(build_server()) as client:
        main = await client.read_resource("skill://learning-tracker/SKILL.md")
        text = main.contents[0].text  # type: ignore[union-attr]
        assert text.startswith("---\nname: learning-tracker") and "get_overview" in text
        ref = await client.read_resource("skill://learning-tracker/references/roadmap-quality.md")
        assert "Worked example" in ref.contents[0].text  # type: ignore[union-attr]
    with TestClient(create_app()) as http:
        r = http.get("/api/skill.zip")
        names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
        assert "learning-tracker/SKILL.md" in names and "learning-tracker/references/tools.md" in names
