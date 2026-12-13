"""Spaced revision: the ladder, recall, log matches as revisions, plan candidates, by hand, undo."""

from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient
from mcp import Client
from test_human_edits import active_goal as http_goal
from test_human_edits import undo as http_undo
from test_logs import active_goal, match
from test_mcp_tools import call, call_error

from learning_tracker import revision
from learning_tracker.app import create_app
from learning_tracker.db import session_scope
from learning_tracker.mcp_server import build_server
from learning_tracker.models import DailyPlan, PlanBlock

TODAY = date.today()


def ago(days: int) -> str:
    return (TODAY - timedelta(days=days)).isoformat()


def in_days(days: int) -> str:
    return (TODAY + timedelta(days=days)).isoformat()


def row(queue: dict[str, Any], topic_id: int) -> dict[str, Any]:
    return next(r for r in queue["due"] + queue["upcoming"] if r["topic_id"] == topic_id)


async def introduce(client: Client, goal_id: int, topic_id: int, days_ago: int, level: int = 1) -> dict[str, Any]:
    return await call(
        client,
        "submit_log",
        {"goal_id": goal_id, "raw_text": "studied", "day": ago(days_ago), "matches": [match(topic_id, level)]},
    )


async def test_ladder_and_recall() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        await introduce(client, goal_id, t["Images"], days_ago=4)
        queue = await call(client, "get_revision_queue", {})
        images = row(queue, t["Images"])
        assert images["is_due"] and images["overdue_days"] == 3 and images["step"] == 1
        assert queue["ladder_days"] == [1, 3, 7, 21, 60]

        out = await call(client, "record_revision", {"topic_id": t["Images"], "recall": "good", "note": "I remembered"})
        assert out["schedule"]["step"] == 2 and out["schedule"]["due"] == in_days(3)
        out = await call(client, "record_revision", {"topic_id": t["Images"], "recall": "hard", "note": "slowly"})
        assert out["schedule"]["step"] == 2 and out["schedule"]["due"] == in_days(3)
        out = await call(client, "record_revision", {"topic_id": t["Images"], "recall": "forgot", "note": "blank"})
        assert out["schedule"]["step"] == 1 and out["schedule"]["due"] == in_days(1)
        assert out["schedule"]["revisions"] == 3

        # Undo removes the last revision only.
        await call(client, "undo_last_action", {"confirm": True})
        assert row(await call(client, "get_revision_queue", {}), t["Images"])["due"] == in_days(3)

        # Not-started topics can't be revised and never enter the queue.
        msg = await call_error(client, "record_revision", {"topic_id": t["Bridge"], "recall": "good", "note": "x"})
        assert "not started" in msg


async def test_level_change_restarts_the_clock_and_same_level_logs_count() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        await introduce(client, goal_id, t["Images"], days_ago=10)
        # A log at the same level: a good revision tied to the log, today.
        log = await call(
            client,
            "submit_log",
            {"goal_id": goal_id, "raw_text": "went over images", "matches": [match(t["Images"], 1)]},
        )
        assert log["revised"] == [{"topic_id": t["Images"], "path": "Containers › Images", "recall": "good"}]
        images = row(await call(client, "get_revision_queue", {}), t["Images"])
        assert images["last_revised"] == TODAY.isoformat() and images["due"] == in_days(3)

        # Undoing the log (match and log) voids the revision with it.
        await call(client, "undo_last_action", {"confirm": True})
        images = row(await call(client, "get_revision_queue", {}), t["Images"])
        assert images["last_revised"] is None and images["overdue_days"] == 9

        # A level change starts the ladder again from that day.
        await introduce(client, goal_id, t["Images"], days_ago=0, level=2)
        images = row(await call(client, "get_revision_queue", {}), t["Images"])
        assert images["learned_on"] == TODAY.isoformat() and images["due"] == in_days(1) and images["revisions"] == 0


async def test_due_topics_become_revise_candidates_and_show_in_overview_and_tree() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        await introduce(client, goal_id, t["Images"], days_ago=3)
        candidates = await call(client, "get_plan_candidates", {"goal_id": goal_id})
        images = next(c for c in candidates["candidates"] if c["topic_id"] == t["Images"])
        assert images["reason"].startswith("revise: due 2 days ago (step 1 of 5)")
        assert images["revision"]["is_due"] is True

        overview = await call(client, "get_overview")
        assert overview["goals"][0]["revisions_due"] == 1

        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        node = tree["modules"][0]["topics"][0]
        assert node["title"] == "Images" and node["revision"]["due"] == ago(2)

        # Paused goals drop out of the queue.
        await call(client, "pause_goal", {"goal_id": goal_id, "paused": True, "learner_approved": True})
        assert (await call(client, "get_revision_queue", {}))["due"] == []
        assert "paused" in await call_error(
            client, "record_revision", {"topic_id": t["Images"], "recall": "good", "note": "x"}
        )


def test_by_hand_on_now_and_from_a_revise_block() -> None:
    client = TestClient(create_app())
    gid, topics = http_goal()
    body = {"raw_text": "images", "day": ago(2), "levels": [{"topic_id": topics["Images"], "level": 1}]}
    res = client.post(f"/api/goals/{gid}/logs", json=body)
    assert res.status_code == 200, res.text

    queue = client.get("/api/revisions").json()
    assert [r["title"] for r in queue["due"]] == ["Images"]

    res = client.post(f"/api/topics/{topics['Images']}/revisions", json={"recall": "hard"})
    assert res.status_code == 200, res.text
    assert res.json()["schedule"]["due"] == in_days(1)
    http_undo(client)
    assert client.get("/api/revisions").json()["due"][0]["revisions"] == 0

    # Ticking a revise block with recall records the revision with it; undo reverses both.
    with session_scope() as s:
        plan = DailyPlan(goal_id=gid, day=TODAY, hours=0.5)
        s.add(plan)
        s.flush()
        block = PlanBlock(
            plan_id=plan.id or 0, topic_id=topics["Images"], title="Revise images", minutes=30, mode="revise"
        )
        s.add(block)
        s.flush()
        block_id = block.id
    res = client.post(f"/api/plan-blocks/{block_id}", json={"status": "done", "recall": "good"})
    assert res.status_code == 200, res.text
    images = client.get("/api/revisions").json()["upcoming"][0]
    assert images["step"] == 2 and images["due"] == in_days(3)
    http_undo(client)
    assert client.get("/api/revisions").json()["due"][0]["revisions"] == 0
    with session_scope() as s:
        assert s.get(PlanBlock, block_id).status == "todo"  # type: ignore[union-attr]


async def test_weekly_review_counts_revisions_and_delete_goal_removes_them() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        await introduce(client, goal_id, t["Images"], days_ago=0)
        await call(client, "record_revision", {"topic_id": t["Images"], "recall": "good", "note": "ok"})
        review = await call(client, "get_weekly_review", {"goal_id": goal_id, "week": TODAY.isoformat()})
        assert review["figures"]["revisions"] == 1
        with session_scope() as s:
            assert revision.last_id(s) >= 1
        result = await call(
            client, "delete_goal", {"goal_id": goal_id, "confirm_title": "Learn Docker", "learner_confirmed": True}
        )
        assert result["deleted"]["topics"] > 0
