"""Weekly review: computed from evidence, saved summary and next actions, undo, by hand."""

from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient
from mcp import Client
from test_human_edits import active_goal as http_goal
from test_human_edits import undo as http_undo
from test_logs import active_goal, match
from test_mcp_tools import call, call_error

from learning_tracker import review
from learning_tracker.app import create_app
from learning_tracker.db import session_scope
from learning_tracker.mcp_server import build_server
from learning_tracker.models import DailyPlan, PlanBlock

THIS_WEEK = review.week_start(date.today())
LAST_WEEK = THIS_WEEK - timedelta(days=7)


def test_weeks_start_on_monday() -> None:
    assert review.week_start(date(2026, 12, 13)) == date(2026, 12, 7)  # a Sunday
    assert review.week_start(date(2026, 12, 14)) == date(2026, 12, 14)  # a Monday


async def test_moved_counts_only_live_events_in_the_week() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        # Last week: Images introduced, with a concept marked. This week: Bridge introduced.
        await call(
            client,
            "submit_log",
            {
                "goal_id": goal_id,
                "raw_text": "Read the basics of images",
                "hours": 2,
                "day": LAST_WEEK.isoformat(),
                "matches": [match(t["Images"], 1, concepts=["Images basics"])],
            },
        )
        await call(
            client,
            "submit_log",
            {
                "goal_id": goal_id,
                "raw_text": "Tried bridge networks",
                "hours": 1,
                "day": date.today().isoformat(),
                "matches": [match(t["Bridge"], 1)],
            },
        )

        overview = await call(client, "get_overview")
        assert overview["goals"][0]["weekly_review_due"] is True

        last = await call(client, "get_weekly_review", {"goal_id": goal_id})
        assert last["week_start"] == LAST_WEEK.isoformat()  # last week is due, so it is the default
        assert [m["title"] for m in last["moved"]] == ["Images"]
        images = last["moved"][0]
        assert (images["from_level_name"], images["to_level_name"]) == ("not started", "introduced")
        assert images["concepts_done"] == ["Images basics"] and images["evidence"] == ["read"]
        assert last["figures"]["hours_logged"] == 2 and last["figures"]["items_done"] == 1
        assert last["first_snapshot"] is True and last["comparison"] is None

        now = await call(client, "get_weekly_review", {"goal_id": goal_id, "week": date.today().isoformat()})
        assert [m["title"] for m in now["moved"]] == ["Bridge"]

        # Undoing this week's log takes it out of Moved.
        await call(client, "undo_last_action", {"confirm": True})
        now = await call(client, "get_weekly_review", {"goal_id": goal_id, "week": date.today().isoformat()})
        assert now["moved"] == [] and now["figures"]["topics_moved"] == 0


async def test_stuck_lists_old_introduced_topics_skipped_blocks_and_unmatched_logs() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        old = date.today() - timedelta(days=10)
        await call(
            client,
            "submit_log",
            {
                "goal_id": goal_id,
                "raw_text": "images intro",
                "day": old.isoformat(),
                "matches": [match(t["Images"], 1)],
            },
        )
        await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "something not matched yet"})
        with session_scope() as s:
            plan = DailyPlan(goal_id=goal_id, day=date.today(), hours=1)
            s.add(plan)
            s.flush()
            s.add(PlanBlock(plan_id=plan.id or 0, title="Volumes drill", minutes=30, status="skipped", note="tired"))

        out = await call(client, "get_weekly_review", {"goal_id": goal_id, "week": date.today().isoformat()})
        assert [x["title"] for x in out["stuck"]["topics"]] == ["Images"]
        assert out["stuck"]["topics"][0]["days"] >= 7
        assert [(b["title"], b["note"]) for b in out["stuck"]["skipped_blocks"]] == [("Volumes drill", "tired")]
        assert [x["text"] for x in out["stuck"]["unmatched_logs"]] == ["something not matched yet"]
        assert out["figures"]["planned_minutes"] == 30 and out["figures"]["done_minutes"] == 0


async def test_agent_rules_replace_and_undo() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        week = THIS_WEEK.isoformat()
        msg = await call_error(
            client, "save_weekly_review", {"goal_id": goal_id, "week": week, "summary": "", "next_actions": []}
        )
        assert "no summary" in msg and "no next actions" in msg

        msg = await call_error(
            client,
            "save_weekly_review",
            {"goal_id": goal_id, "week": week, "summary": "ok", "next_actions": [{"text": "x", "topic_id": 99999}]},
        )
        assert "not an atomic topic" in msg

        future = (THIS_WEEK + timedelta(days=7)).isoformat()
        msg = await call_error(
            client,
            "save_weekly_review",
            {"goal_id": goal_id, "week": future, "summary": "ok", "next_actions": [{"text": "x"}]},
        )
        assert "not started yet" in msg

        first = {
            "goal_id": goal_id,
            "week": week,
            "summary": "A first look.\\nNothing logged yet.",
            "next_actions": [{"text": "Practise images", "topic_id": t["Images"]}],
        }
        saved = await call(client, "save_weekly_review", first)
        assert saved["saved"]["summary"] == "A first look.\nNothing logged yet."
        assert saved["saved"]["next_actions"] == [{"text": "Practise images", "topic_id": t["Images"]}]
        assert saved["saved"]["created_by"] == "agent"

        again = first | {"summary": "Second take."}
        assert "already has a review" in await call_error(client, "save_weekly_review", again)
        replaced = await call(client, "save_weekly_review", again | {"replace": True})
        assert replaced["saved"]["summary"] == "Second take."

        await call(client, "undo_last_action", {"confirm": True})
        back = await call(client, "get_weekly_review", {"goal_id": goal_id, "week": week})
        assert back["saved"]["summary"] == "A first look.\nNothing logged yet."
        await call(client, "undo_last_action", {"confirm": True})
        gone = await call(client, "get_weekly_review", {"goal_id": goal_id, "week": week})
        assert gone["saved"] is None


async def test_second_review_compares_with_the_first() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        await call(
            client,
            "submit_log",
            {
                "goal_id": goal_id,
                "raw_text": "images",
                "hours": 1,
                "day": LAST_WEEK.isoformat(),
                "matches": [match(t["Images"], 1)],
            },
        )
        await call(
            client,
            "save_weekly_review",
            {
                "goal_id": goal_id,
                "week": LAST_WEEK.isoformat(),
                "summary": "Started.",
                "next_actions": [{"text": "Bridge"}],
            },
        )
        await call(
            client,
            "submit_log",
            {"goal_id": goal_id, "raw_text": "bridge", "hours": 3, "matches": [match(t["Bridge"], 1)]},
        )
        out = await call(client, "get_weekly_review", {"goal_id": goal_id, "week": date.today().isoformat()})
        assert out["first_snapshot"] is False
        assert out["previous"]["week_start"] == LAST_WEEK.isoformat()
        assert out["comparison"]["hours_logged"] == 2.0 and out["comparison"]["topics_moved"] == 0


def test_learner_saves_by_hand_with_warnings_and_undo() -> None:
    client = TestClient(create_app())
    gid, topics = http_goal()
    week = THIS_WEEK.isoformat()
    res = client.put(f"/api/goals/{gid}/review/{week}", json={"summary": "", "reflection": "Busy week."})
    assert res.status_code == 200, res.text
    body: dict[str, Any] = res.json()
    assert body["saved"]["reflection"] == "Busy week." and body["saved"]["created_by"] == "you"
    assert any("no next actions" in w for w in body["warnings"])

    # The learner overwrites without replace=true; an unknown topic is still refused.
    res = client.put(f"/api/goals/{gid}/review/{week}", json={"next_actions": [{"text": "x", "topic_id": 99999}]})
    assert res.status_code == 400 and "not an atomic topic" in res.json()["detail"]

    got = client.get(f"/api/goals/{gid}/review", params={"week": week}).json()
    assert got["saved"]["reflection"] == "Busy week."
    http_undo(client)
    assert client.get(f"/api/goals/{gid}/review", params={"week": week}).json()["saved"] is None


async def test_agent_save_keeps_the_learners_reflection_and_delete_goal_removes_reviews() -> None:
    async with Client(build_server()) as client:
        goal_id, _t = await active_goal(client)
        week = THIS_WEEK.isoformat()
        with session_scope() as s:
            review.save(s, goal_id, THIS_WEEK, review.ReviewIn(reflection="Mine."), actor="you")
        out = await call(
            client,
            "save_weekly_review",
            {"goal_id": goal_id, "week": week, "summary": "Agent.", "next_actions": [{"text": "a"}], "replace": True},
        )
        assert out["saved"]["reflection"] == "Mine." and out["saved"]["summary"] == "Agent."
        result = await call(
            client, "delete_goal", {"goal_id": goal_id, "confirm_title": "Learn Docker", "learner_confirmed": True}
        )
        assert result["deleted"]["reviews"] == 1


async def test_draft_goals_have_no_review() -> None:
    async with Client(build_server()) as client:
        goal = await call(client, "create_goal", {"title": "Draft"})
        assert "active goals" in await call_error(client, "get_weekly_review", {"goal_id": goal["id"]})
