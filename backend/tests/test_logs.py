from datetime import date, timedelta
from typing import Any

from mcp import Client
from test_mcp_tools import ROADMAP, call, call_error

from learning_tracker.mcp_server import build_server


async def active_goal(client: Client) -> tuple[int, dict[str, int]]:
    """An active goal from ROADMAP; returns its id and leaf topic ids by title."""
    goal = await call(client, "create_goal", {"title": "Learn Docker"})
    await call(client, "set_goal_structure", {"goal_id": goal["id"], "modules": ROADMAP})
    await call(client, "activate_goal", {"goal_id": goal["id"], "learner_approved": True})
    tree = await call(client, "get_goal_tree", {"goal_id": goal["id"]})
    leaves: dict[str, int] = {}

    def walk(items: list[dict[str, Any]]) -> None:
        for t in items:
            if t["children"]:
                walk(t["children"])
            else:
                leaves[t["title"]] = t["id"]

    for m in tree["modules"]:
        walk(m["topics"])
    return goal["id"], leaves


def match(topic_id: int, level: int, kind: str = "read", confidence: float = 0.9, **extra: Any) -> dict[str, Any]:
    return {
        "topic_id": topic_id,
        "level": level,
        "confidence": confidence,
        "evidence": "from log",
        "evidence_kind": kind,
        **extra,
    }


async def test_log_flow_updates_coverage_and_today() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        submitted = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "Read about images", "hours": 2})
        assert {x["path"] for x in submitted["topics"]} >= {"Containers › Images", "Containers › Networking › Bridge"}
        assert all(x["mastery"] == 0 for x in submitted["topics"])
        assert submitted["day"] == date.today().isoformat()

        # Leaves weigh 16h; Images (4h) to introduced = 4 * 0.30 = 1.2h = 7.5%
        result = await call(
            client, "record_log_matches", {"log_id": submitted["log_id"], "matches": [match(t["Images"], 1)]}
        )
        assert result["applied"] == [{"topic_id": t["Images"], "path": "Containers › Images", "from": 0, "to": 1}]
        assert (result["coverage_before"], result["coverage_after"]) == (0.0, 7.5)
        assert result["today"]["coverage_delta_pct"] == 7.5
        assert result["today"]["hours_logged"] == 2

        snap = await call(client, "get_progress_snapshot", {"goal_id": goal_id})
        assert snap["coverage_pct"] == 7.5
        assert snap["today"]["coverage_delta_pct"] == 7.5

        log = await call(client, "get_log", {"log_id": submitted["log_id"]})
        assert log["status"] == "matched"
        assert log["matches"][0]["from"] == 0 and log["matches"][0]["to"] == 1
        actions = await call(client, "get_action_log", {"limit": 2})
        assert actions[0]["tool"] == "record_log_matches"
        assert "0% → 7.5%" in actions[0]["summary"]


async def test_rules_refuse_whole_batch() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "Lots of things"})
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        networking_parent = tree["modules"][0]["topics"][1]["id"]

        msg = await call_error(
            client,
            "record_log_matches",
            {
                "log_id": log["log_id"],
                "matches": [
                    match(t["Images"], 1),
                    match(t["Images"], 1),  # duplicate
                    match(networking_parent, 1),  # not a leaf
                    match(t["Pods"], 1, confidence=0.5),  # low confidence, unconfirmed
                    match(t["Bridge"], 2, kind="code"),  # jumps two levels
                ],
            },
        )
        assert "Nothing was recorded" in msg
        assert "matched twice" in msg
        assert f"topic {networking_parent} is not a leaf" in msg
        assert "confidence 0.50" in msg
        assert "raise it to 1 at most" in msg
        snap = await call(client, "get_progress_snapshot", {"goal_id": goal_id})
        assert snap["coverage_pct"] == 0

        # Confirmed low-confidence match and project evidence (may jump to applied) pass
        ok = await call(
            client,
            "record_log_matches",
            {
                "log_id": log["log_id"],
                "matches": [
                    match(t["Pods"], 1, confidence=0.5, learner_confirmed=True),
                    match(t["Bridge"], 3, kind="project", outcomes=["Explain and use Bridge"]),
                ],
            },
        )
        assert len(ok["applied"]) == 2


async def test_levels_never_go_down_and_topics_from_other_goals_are_refused() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        first = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "built an image"})
        await call(
            client,
            "record_log_matches",
            {
                "log_id": first["log_id"],
                "matches": [match(t["Images"], 3, "project", outcomes=["Explain and use Images"])],
            },
        )
        second = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "re-read images"})
        result = await call(
            client, "record_log_matches", {"log_id": second["log_id"], "matches": [match(t["Images"], 1)]}
        )
        assert result["applied"] == []
        assert result["skipped"][0]["reason"] == "already at 3"

        other_id, other = await active_goal(client)
        msg = await call_error(
            client, "record_log_matches", {"log_id": second["log_id"], "matches": [match(other["Pods"], 1)]}
        )
        assert "not a leaf topic of 'Learn Docker'" in msg


async def test_logs_need_an_active_goal_and_a_real_day() -> None:
    async with Client(build_server()) as client:
        draft = await call(client, "create_goal", {"title": "Draft"})
        assert "active goals only" in await call_error(client, "submit_log", {"goal_id": draft["id"], "raw_text": "x"})
        goal_id, _ = await active_goal(client)
        tomorrow = (date.today() + timedelta(days=2)).isoformat()
        assert "future" in await call_error(
            client, "submit_log", {"goal_id": goal_id, "raw_text": "x", "day": tomorrow}
        )
        assert "empty" in await call_error(client, "submit_log", {"goal_id": goal_id, "raw_text": "  "})


async def test_backdated_log_counts_on_its_day_and_refreshes_history() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        today = date.today()
        yesterday = today - timedelta(days=1)

        log_today = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "pods"})
        await call(client, "record_log_matches", {"log_id": log_today["log_id"], "matches": [match(t["Pods"], 1)]})
        # Pods 8h * 0.3 = 2.4h = 15%
        log_y = await call(
            client, "submit_log", {"goal_id": goal_id, "raw_text": "images", "day": yesterday.isoformat()}
        )
        result = await call(
            client, "record_log_matches", {"log_id": log_y["log_id"], "matches": [match(t["Images"], 1)]}
        )
        assert result["today"] == {
            "day": yesterday.isoformat(),
            "coverage_delta_pct": 7.5,
            "logs": 1,
            "hours_logged": 0,
        }

        snap = await call(client, "get_progress_snapshot", {"goal_id": goal_id})
        assert snap["coverage_pct"] == 22.5
        assert snap["today"]["coverage_delta_pct"] == 15.0  # only today's evidence

        logs = await call(client, "list_logs", {"goal_id": goal_id})
        assert [x["day"] for x in logs] == [today.isoformat(), yesterday.isoformat()]

        from learning_tracker import services
        from learning_tracker.db import session_scope

        with session_scope() as s:
            history = services.coverage_history(s, goal_id)
        assert [(h["day"], h["coverage_pct"]) for h in history] == [
            (yesterday.isoformat(), 7.5),
            (today.isoformat(), 22.5),  # recomputed after the backdated log
        ]


async def test_timezone_preference_is_validated() -> None:
    async with Client(build_server()) as client:
        await call(client, "update_preferences", {"changes": {"timezone": "Asia/Dhaka"}})
        assert (await call(client, "get_learner_profile"))["timezone"] == "Asia/Dhaka"
        result = await client.call_tool("update_preferences", {"changes": {"timezone": "Mars/Base"}})
        assert result.is_error
