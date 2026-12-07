from datetime import date, timedelta
from typing import Any

from fastapi.testclient import TestClient
from mcp import Client
from test_logs import active_goal, match
from test_mcp_tools import call, call_error

from learning_tracker.app import create_app
from learning_tracker.db import session_scope
from learning_tracker.mcp_server import build_server
from learning_tracker.models import Mastery, MasteryEvent

DETAIL = {
    "steps": ["Read the section and note three key ideas", "Do the exercise at the end"],
    "sources": [{"title": "Docker Deep Dive, ch. 3", "note": "pages 40-55"}],
}


def block(title: str, minutes: int, topic_id: int | None = None, **extra: Any) -> dict[str, Any]:
    """A plan block with the steps and sources every block needs (override them through extra)."""
    return {"title": title, "minutes": minutes, "topic_id": topic_id, **DETAIL, **extra}


async def test_candidates_rank_gaps_stuck_next_then_deepen() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)  # leaves in order: Images, Bridge, Ports, Pods
        with session_scope() as s:
            s.add(MasteryEvent(topic_id=t["Bridge"], level=Mastery.INTRODUCED, day=date.today() - timedelta(days=9)))
            s.add(MasteryEvent(topic_id=t["Ports"], level=Mastery.PRACTICED, day=date.today()))
        result = await call(client, "get_plan_candidates", {"goal_id": goal_id})
        order = [(c["path"].split(" › ")[-1], c["reason"].split(":")[0]) for c in result["candidates"]]
        assert order == [("Images", "gap"), ("Bridge", "stuck"), ("Pods", "next"), ("Ports", "deepen")]
        assert result["candidates"][3]["hours_to_applied"] == 0.7  # 2h * (1 - 0.65)
        assert result["has_plan_today"] is False
        assert result["defaults"]["hours"] == 2.0
        assert result["pace"]["hours_left"] > 0


async def test_create_plan_rules_and_replace() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        args = {
            "goal_id": goal_id,
            "hours": 2,
            "mode": "practice",
            "summary": "Images, then networking",
            "blocks": [
                block("Write a Dockerfile", 60, t["Images"], deliverable="image builds", start="19:00"),
                block("Bridge network lab", 55, t["Bridge"]),
            ],
        }
        plan = await call(client, "create_daily_plan", args)
        assert plan["minutes_planned"] == 115 and plan["mode"] == "practice"
        assert plan["blocks"][0]["topic"] == "Containers › Images"
        assert plan["blocks"][0]["start"] == "19:00"

        # One plan per day unless the learner agreed to replace it
        assert "replace=true" in await call_error(client, "create_daily_plan", args)
        replaced = await call(client, "create_daily_plan", {**args, "replace": True, "blocks": [block("Project", 120)]})
        assert replaced["id"] == plan["id"] and len(replaced["blocks"]) == 1

        too_short = {**args, "replace": True, "blocks": [block("Short", 60)]}
        assert "add up to 60 min but the target is 120 min" in await call_error(client, "create_daily_plan", too_short)
        other_id, other = await active_goal(client)
        foreign = {**args, "replace": True, "blocks": [block("Pods", 120, other["Pods"])]}
        assert "not part of 'Learn Docker'" in await call_error(client, "create_daily_plan", foreign)
        past = {**args, "day": (date.today() - timedelta(days=1)).isoformat()}
        assert "today or up to a week ahead" in await call_error(client, "create_daily_plan", past)
        bad_time = await client.call_tool("create_daily_plan", {**args, "blocks": [block("x", 120, start="7pm")]})
        assert bad_time.is_error

        draft = await call(client, "create_goal", {"title": "Draft"})
        assert "active goals" in await call_error(client, "create_daily_plan", {**args, "goal_id": draft["id"]})


async def test_ticking_blocks_does_not_change_mastery() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        plan = await call(
            client,
            "create_daily_plan",
            {
                "goal_id": goal_id,
                "hours": 1,
                "blocks": [block("Images", 30, t["Images"]), block("Pods", 30, t["Pods"])],
            },
        )
        first, second = plan["blocks"]
        done = await call(client, "update_plan_block", {"block_id": first["id"], "status": "done", "note": "easy"})
        assert done == {"id": first["id"], "status": "done", "note": "easy"}

        today_plan = await call(client, "get_plan", {"goal_id": goal_id})
        assert today_plan["minutes_done"] == 30
        snap = await call(client, "get_progress_snapshot", {"goal_id": goal_id})
        assert snap["coverage_pct"] == 0  # only logs move mastery

        # The log flow sees today's blocks so the agent can ask about the rest
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "did images"})
        assert [(b["title"], b["status"]) for b in log["plan_blocks"]] == [("Images", "done"), ("Pods", "todo")]
        await call(client, "record_log_matches", {"log_id": log["log_id"], "matches": [match(t["Images"], 1)]})

        # The dashboard can tick the learner's own blocks
        api = TestClient(create_app())
        res = api.post(f"/api/plan-blocks/{second['id']}", json={"status": "skipped"})
        assert res.json()["status"] == "skipped"
        assert api.get(f"/api/goals/{goal_id}/plan").json()["blocks"][1]["status"] == "skipped"
        assert api.post("/api/plan-blocks/999", json={"status": "done"}).status_code == 404
        assert api.post(f"/api/plan-blocks/{second['id']}", json={"status": "finished"}).status_code == 422
        actions = await call(client, "get_action_log", {"limit": 1})
        assert actions[0]["summary"] == "You marked 'Pods' skipped"


async def test_no_plan_is_null() -> None:
    async with Client(build_server()) as client:
        goal_id, _ = await active_goal(client)
        result = await client.call_tool("get_plan", {"goal_id": goal_id})
        assert not result.is_error
        assert TestClient(create_app()).get(f"/api/goals/{goal_id}/plan").json() is None
