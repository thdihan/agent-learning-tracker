from fastapi.testclient import TestClient
from mcp import Client
from sqlmodel import select
from test_logs import active_goal, match
from test_mcp_tools import ROADMAP, call, call_error, deep

from learning_tracker.app import create_app
from learning_tracker.config import get_settings
from learning_tracker.db import session_scope
from learning_tracker.mcp_server import build_server
from learning_tracker.models import Goal, LogEntry, MasteryEvent, Module, NoteSheet, Resource, Topic

THIN = [
    {
        "title": "Python for engineers",
        "topics": [
            {"title": "DEV-01 · Python for engineers", "est_hours": 20, "description": "See the guideline page"}
        ],
    }
]


async def test_a_thin_roadmap_lists_its_gaps_and_cannot_be_approved() -> None:
    async with Client(build_server()) as client:
        goal = await call(client, "create_goal", {"title": "AI engineer"})
        result = await call(client, "set_goal_structure", {"goal_id": goal["id"], "modules": THIN})
        gaps = " ".join(result["gaps"])
        assert "milestone" in gaps and "concepts" in gaps and "outcome" in gaps and "how to proceed" in gaps
        assert "split it into smaller topics" in gaps
        error = await call_error(client, "activate_goal", {"goal_id": goal["id"], "learner_approved": True})
        assert "not detailed enough" in error

        detailed = deep(
            [
                {
                    "title": "Python for engineers",
                    "topics": [
                        {
                            "title": "Core Python",
                            "est_hours": 20,
                            "subtopics": [
                                {
                                    "title": "Data model",
                                    "est_hours": 6,
                                    "concepts": ["dunder methods", "iteration protocol", "mutability"],
                                    "outcomes": ["Write a class that works with len, iter and in"],
                                    "approach": "1. Read Fluent Python ch. 1\n2. Build a Deck class",
                                },
                                {"title": "Typing", "est_hours": 6},
                                {"title": "Async", "est_hours": 8},
                            ],
                        }
                    ],
                }
            ]
        )
        result = await call(client, "set_goal_structure", {"goal_id": goal["id"], "modules": detailed})
        assert result["gaps"] == []
        await call(client, "activate_goal", {"goal_id": goal["id"], "learner_approved": True})

        tree = await call(client, "get_goal_tree", {"goal_id": goal["id"], "detail": True})
        data_model = tree["modules"][0]["topics"][0]["children"][0]
        assert data_model["concepts"] == ["dunder methods", "iteration protocol", "mutability"]
        assert data_model["approach"].startswith("1. Read")
        light = await call(client, "get_goal_tree", {"goal_id": goal["id"]})
        assert "concepts" not in light["modules"][0]["topics"][0]["children"][0]


async def test_proposals_need_detail_and_can_deepen_a_topic() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        module = tree["modules"][1]["id"]
        thin = {"op": "add_topic", "module_id": module, "topic": {"title": "Helm", "est_hours": 3}}
        args = {"goal_id": goal_id, "title": "Add Helm", "reason": "charts", "kind": "new", "changes": [thin]}
        assert "concepts" in await call_error(client, "propose_goal_change", args)

        edit = {
            "op": "edit_topic",
            "topic_id": t["Pods"],
            "concepts": ["pod lifecycle", "init containers", "probes"],
            "outcomes": ["Debug a crash-looping pod"],
            "approach": "Run kubectl describe on a broken pod.",
        }
        args = {"goal_id": goal_id, "title": "Deepen Pods", "reason": "thin", "kind": "deepen", "changes": [edit]}
        proposal = await call(client, "propose_goal_change", args)
        assert "3 concepts" in proposal["changes"][0]
        await call(
            client, "resolve_proposal", {"proposal_id": proposal["id"], "approve": True, "learner_confirmed": True}
        )
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id, "detail": True})
        assert tree["modules"][1]["topics"][0]["concepts"][2] == "probes"


async def test_delete_goal_removes_its_data_and_notes() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        other = await call(client, "create_goal", {"title": "Other"})
        await call(client, "set_goal_structure", {"goal_id": other["id"], "modules": ROADMAP})
        text = await call(client, "add_text_resource", {"title": "Book", "text": "# One\n\ntext", "goal_id": goal_id})
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "images", "hours": 1})
        await call(client, "record_log_matches", {"log_id": log["log_id"], "matches": [match(t["Images"], 1)]})
        note = await call(client, "upsert_note_sheet", {"topic_id": t["Images"], "markdown": "# Images\n\nlayers"})
        notes_dir = get_settings().notes_dir
        assert (notes_dir / note["path"]).exists()

        assert "explicit yes" in await call_error(
            client, "delete_goal", {"goal_id": goal_id, "confirm_title": "Learn Docker", "learner_confirmed": False}
        )
        assert "Nothing was deleted" in await call_error(
            client, "delete_goal", {"goal_id": goal_id, "confirm_title": "Other", "learner_confirmed": True}
        )
        goals = {g["id"]: g["title"] for g in await call(client, "list_goals")}
        result = await call(
            client, "delete_goal", {"goal_id": goal_id, "confirm_title": goals[goal_id], "learner_confirmed": True}
        )
        assert result["deleted"]["logs"] == 1 and result["deleted"]["notes"] == 1
        assert not (notes_dir / note["path"]).exists()
        assert [g["id"] for g in await call(client, "list_goals")] == [other["id"]]
        with session_scope() as s:
            assert s.get(Goal, goal_id) is None
            assert s.exec(select(LogEntry)).all() == [] and s.exec(select(MasteryEvent)).all() == []
            assert s.exec(select(NoteSheet)).all() == []
            assert s.get(Resource, text["id"]).goal_id is None  # type: ignore[union-attr]
            other_modules = s.exec(select(Module)).all()
            assert {m.goal_id for m in other_modules} == {other["id"]}
            assert len(s.exec(select(Topic)).all()) == 5
        assert await call(client, "search_notes", {"query": "layers"}) == []
        preview = await call(client, "undo_last_action", {})
        assert not preview["undoable"] and "cannot be restored" in preview["reason"]


async def test_dashboard_delete_needs_the_title() -> None:
    async with Client(build_server()) as client:
        goal_id, _ = await active_goal(client)
    with TestClient(create_app()) as http:
        assert http.post(f"/api/goals/{goal_id}/delete", json={"confirm_title": "nope"}).status_code == 409
        title = http.get(f"/api/goals/{goal_id}/tree").json()["title"]
        assert http.post(f"/api/goals/{goal_id}/delete", json={"confirm_title": title}).is_success
        assert http.get("/api/goals").json() == []
        assert http.post("/api/goals/999/delete", json={"confirm_title": "x"}).status_code == 404
