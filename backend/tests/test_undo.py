from datetime import date, timedelta

from fastapi.testclient import TestClient
from mcp import Client
from sqlmodel import select
from test_logs import active_goal, match
from test_mcp_tools import ROADMAP, call, call_error, deep
from test_plans import DETAIL

from learning_tracker.app import create_app
from learning_tracker.db import session_scope
from learning_tracker.mcp_server import build_server
from learning_tracker.models import LogEntry, MasteryEvent


async def undo(client: Client) -> dict:
    return await call(client, "undo_last_action", {"confirm": True})


async def test_preview_changes_nothing_and_steps_back_through_a_goal() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "Read about images", "hours": 1})
        await call(client, "record_log_matches", {"log_id": log["log_id"], "matches": [match(t["Images"], 1)]})
        assert (await call(client, "get_progress_snapshot", {"goal_id": goal_id}))["coverage_pct"] == 7.5

        preview = await call(client, "undo_last_action", {})
        assert preview["undoable"] and preview["action"]["tool"] == "record_log_matches"
        assert (await call(client, "get_progress_snapshot", {"goal_id": goal_id}))["coverage_pct"] == 7.5

        done = await undo(client)
        assert done["undone"]["tool"] == "record_log_matches" and "Voided 1" in done["effect"]
        assert (await call(client, "get_progress_snapshot", {"goal_id": goal_id}))["coverage_pct"] == 0
        entry = await call(client, "get_log", {"log_id": log["log_id"]})
        assert entry["status"] == "waiting" and entry["matches"] == []
        with session_scope() as s:  # mastery stays append-only: the event is voided, not deleted
            events = s.exec(select(MasteryEvent)).all()
            assert len(events) == 1 and events[0].voided_at is not None

        # matching again after an undo works from the restored level
        await call(client, "record_log_matches", {"log_id": log["log_id"], "matches": [match(t["Images"], 1)]})
        await undo(client)

        assert (await undo(client))["undone"]["tool"] == "submit_log"
        with session_scope() as s:
            assert s.exec(select(LogEntry)).all() == []
            assert s.exec(select(MasteryEvent)).all() == []  # voided matches go with their log
        assert (await undo(client))["undone"]["tool"] == "activate_goal"
        assert (await call(client, "get_goal_tree", {"goal_id": goal_id}))["status"] == "draft"
        assert (await undo(client))["undone"]["tool"] == "set_goal_structure"
        assert (await call(client, "get_goal_tree", {"goal_id": goal_id}))["modules"] == []
        assert (await undo(client))["undone"]["tool"] == "create_goal"
        assert await call(client, "list_goals") == []
        assert "nothing to undo" in await call_error(client, "undo_last_action", {"confirm": True})

        actions = await call(client, "get_action_log", {"limit": 50})
        assert "undo" not in actions[0]["payload"]
        undone = [a for a in actions if a["tool"] != "undo_last_action"]
        assert all(a["undone_at"] and not a["undoable"] for a in undone)


async def test_restructuring_a_draft_restores_the_earlier_roadmap() -> None:
    async with Client(build_server()) as client:
        goal = await call(client, "create_goal", {"title": "Docker"})
        await call(client, "set_goal_structure", {"goal_id": goal["id"], "modules": ROADMAP})
        await call(client, "set_goal_structure", {"goal_id": goal["id"], "modules": [ROADMAP[1]]})
        await undo(client)
        tree = await call(client, "get_goal_tree", {"goal_id": goal["id"]})
        assert [m["title"] for m in tree["modules"]] == ["Containers", "Orchestration"]
        networking = tree["modules"][0]["topics"][1]
        assert [s["title"] for s in networking["subtopics"]] == ["Bridge", "Ports"]


def block(topic_id: int, minutes: int, title: str) -> dict:
    return {"topic_id": topic_id, "minutes": minutes, "title": title, "mode": "learn"} | DETAIL


async def test_plans_and_ticks() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        first = await call(
            client,
            "create_daily_plan",
            {"goal_id": goal_id, "hours": 1, "blocks": [block(t["Images"], 60, "Images")]},
        )
        await call(client, "update_plan_block", {"block_id": first["blocks"][0]["id"], "status": "done"})
        await call(
            client,
            "create_daily_plan",
            {"goal_id": goal_id, "hours": 2, "replace": True, "blocks": [block(t["Pods"], 120, "Pods")]},
        )
        await undo(client)
        plan = await call(client, "get_plan", {"goal_id": goal_id})
        assert [(b["title"], b["status"]) for b in plan["blocks"]] == [("Images", "done")]

        await undo(client)  # the tick
        plan = await call(client, "get_plan", {"goal_id": goal_id})
        assert plan["blocks"][0]["status"] == "todo"
        await undo(client)  # the first plan
        assert await call(client, "get_plan", {"goal_id": goal_id}) is None


async def test_proposals() -> None:
    async with Client(build_server()) as client:
        goal_id, _ = await active_goal(client)
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        orchestration = tree["modules"][1]["id"]
        change = {"op": "add_topic", "module_id": orchestration, "topic": deep({"title": "Helm", "est_hours": 3})}
        args = {"goal_id": goal_id, "title": "Add Helm", "reason": "You use charts", "kind": "new", "changes": [change]}
        proposal = await call(client, "propose_goal_change", args)
        await undo(client)
        assert await call(client, "list_proposals", {"goal_id": goal_id}) == []

        proposal = await call(client, "propose_goal_change", args)
        decide = {"proposal_id": proposal["id"], "learner_confirmed": True}
        await call(client, "resolve_proposal", decide | {"approve": False})
        await undo(client)
        waiting = await call(client, "list_proposals", {"goal_id": goal_id, "status": "proposed"})
        assert [p["id"] for p in waiting] == [proposal["id"]]

        await call(client, "resolve_proposal", decide | {"approve": True})
        preview = await call(client, "undo_last_action", {})
        assert not preview["undoable"] and "reverse change" in preview["reason"]
        error = await call_error(client, "undo_last_action", {"confirm": True})
        assert "cannot be undone" in error
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert tree["version"] == 2


async def test_notes_revert_to_the_previous_version() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        await call(client, "upsert_note_sheet", {"topic_id": t["Images"], "markdown": "# Images\n\nfirst take"})
        svg = '<svg viewBox="0 0 10 10"><title>Box</title><rect width="5" height="5"/></svg>'
        await call(client, "upsert_note_sheet", {"topic_id": t["Images"], "markdown": f"# Images\n\nlayers\n\n{svg}"})
        unchanged = await call(client, "upsert_note_sheet", {"topic_id": t["Images"], "markdown": "x"})
        assert unchanged["commit"]

        await undo(client)  # "x"
        await undo(client)  # back to "first take", diagram removed
        assert "first take" in await call(client, "read_note_sheet", {"topic_id": t["Images"]})
        assert await call(client, "search_notes", {"query": "layers"}) == []
        assert [h["title"] for h in await call(client, "search_notes", {"query": "first take"})] == ["Images"]
        history = await call(client, "get_note_history", {"topic_id": t["Images"]})
        assert history[0]["message"].startswith("undo:")

        await undo(client)  # the sheet did not exist before
        assert await call(client, "read_note_sheet", {"topic_id": t["Images"]}) == ""
        assert await call(client, "list_note_sheets", {"goal_id": goal_id}) == []


async def test_preferences_and_resources() -> None:
    async with Client(build_server()) as client:
        await call(client, "update_preferences", {"changes": {"default_hours": 3, "timezone": "Asia/Dhaka"}})
        await call(client, "update_preferences", {"changes": {"default_hours": 5}})
        await undo(client)
        profile = await call(client, "get_learner_profile")
        assert (profile["default_hours"], profile["timezone"]) == (3, "Asia/Dhaka")

        goal = await call(client, "create_goal", {"title": "Docker"})
        text = await call(client, "add_text_resource", {"title": "Syllabus", "text": "# Week 1\n\nImages"})
        await call(client, "link_resources_to_goal", {"goal_id": goal["id"], "resource_ids": [text["id"]]})
        await undo(client)
        assert (await call(client, "list_resources", {}))[0]["goal_id"] is None
        await undo(client)
        assert await call(client, "list_resources", {}) == []


async def test_dashboard_tick_can_be_undone_by_the_agent() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        plan = await call(
            client,
            "create_daily_plan",
            {"goal_id": goal_id, "hours": 1, "blocks": [block(t["Images"], 60, "Images")]},
        )
        with TestClient(create_app()) as http:
            assert http.post(f"/api/plan-blocks/{plan['blocks'][0]['id']}", json={"status": "skipped"}).is_success
            actions = http.get("/api/actions").json()
            assert actions[0]["undoable"] and "undo" not in actions[0]["payload"]
        assert (await undo(client))["undone"]["summary"].startswith("You marked")
        assert (await call(client, "get_plan", {"goal_id": goal_id}))["blocks"][0]["status"] == "todo"


async def test_backdated_match_undo_recomputes_snapshots() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        day = (date.today() - timedelta(days=2)).isoformat()
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "pods", "day": day})
        await call(client, "record_log_matches", {"log_id": log["log_id"], "matches": [match(t["Pods"], 1)]})
        report = await call(client, "get_progress_report", {"goal_id": goal_id, "days": 7})
        assert report["series"][0]["day"] == day and report["series"][0]["coverage_pct"] == 15.0
        await undo(client)
        report = await call(client, "get_progress_report", {"goal_id": goal_id, "days": 7})
        assert all(p["coverage_pct"] == 0 for p in report["series"])
