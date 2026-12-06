from datetime import date, timedelta

from fastapi.testclient import TestClient
from mcp import Client
from test_logs import match
from test_mcp_tools import ROADMAP, call

from learning_tracker.app import create_app
from learning_tracker.mcp_server import build_server
from learning_tracker.progress import _streaks


def ago(n: int) -> str:
    return (date.today() - timedelta(days=n)).isoformat()


async def goal_with_target(client: Client, target: date | None) -> tuple[int, dict[str, int]]:
    args: dict = {"title": "Learn Docker"}
    if target:
        args["target_date"] = target.isoformat()
    goal = await call(client, "create_goal", args)
    await call(client, "set_goal_structure", {"goal_id": goal["id"], "modules": ROADMAP})
    await call(client, "activate_goal", {"goal_id": goal["id"], "learner_approved": True})
    tree = await call(client, "get_goal_tree", {"goal_id": goal["id"]})
    ids = {"Images": tree["modules"][0]["topics"][0]["id"], "Pods": tree["modules"][1]["topics"][0]["id"]}
    return goal["id"], ids


async def log(client: Client, goal_id: int, days_ago: int, hours: float, topic: int, level: int) -> None:
    entry = await call(
        client, "submit_log", {"goal_id": goal_id, "raw_text": "studied", "hours": hours, "day": ago(days_ago)}
    )
    await call(client, "record_log_matches", {"log_id": entry["log_id"], "matches": [match(topic, level)]})


async def test_series_pace_and_modules() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await goal_with_target(client, date.today() + timedelta(days=60))
        await log(client, goal_id, 6, 2, t["Pods"], 1)  # 8h * 0.30 = 2.4h covered
        await log(client, goal_id, 3, 1.5, t["Images"], 1)  # + 1.2h
        await log(client, goal_id, 0, 1, t["Pods"], 2)  # Pods to practiced: + 8 * 0.35 = 2.8h

        report = await call(client, "get_progress_report", {"goal_id": goal_id, "days": 30})
        series = report["series"]
        assert series[0]["day"] == ago(6) and series[-1]["day"] == ago(0) and len(series) == 7
        by_day = {p["day"]: p for p in series}
        assert by_day[ago(6)]["coverage_pct"] == 15.0 and by_day[ago(6)]["hours_logged"] == 2
        assert by_day[ago(5)]["coverage_pct"] == 15.0 and by_day[ago(5)]["hours_logged"] == 0  # carried forward
        assert by_day[ago(3)]["coverage_pct"] == 22.5
        assert series[-1]["coverage_pct"] == report["coverage_pct"] == 40.0

        pace = report["pace"]
        assert pace["window_days"] == 7  # the goal is a week old: pace over at least a week
        assert pace["covered_hours_per_week"] == 6.4 and pace["logged_hours_per_week"] == 4.5
        assert pace["remaining_hours"] == 9.6
        assert pace["projected_finish"] == (date.today() + timedelta(days=11)).isoformat()
        assert pace["status"] == "on_track" and pace["days_left"] == 60
        assert pace["needed_hours_per_week"] == 1.12

        assert report["week"] == {"coverage_delta_pct": 40.0, "hours_logged": 4.5, "topics_moved": 2}
        assert report["streak"]["current_days"] == 1 and report["streak"]["active_days_28"] == 3
        containers, orchestration = report["modules"]
        assert containers["hours_by_level"] == [4, 4, 0, 0]  # Images introduced; Bridge, Ports untouched
        assert orchestration["hours_by_level"] == [0, 0, 8, 0]


async def test_statuses() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await goal_with_target(client, None)
        assert (await call(client, "get_progress_report", {"goal_id": goal_id}))["pace"]["status"] == "no_data"
        await log(client, goal_id, 1, 1, t["Images"], 1)
        report = await call(client, "get_progress_report", {"goal_id": goal_id})
        assert report["pace"]["status"] == "no_target" and report["pace"]["needed_hours_per_week"] is None

        tight, t2 = await goal_with_target(client, date.today() + timedelta(days=2))
        await log(client, tight, 0, 1, t2["Images"], 1)
        pace = (await call(client, "get_progress_report", {"goal_id": tight}))["pace"]
        assert pace["status"] == "behind" and pace["needed_hours_per_week"] > pace["covered_hours_per_week"]


def test_streaks() -> None:
    today = date(2026, 12, 6)
    days = {today - timedelta(days=n) for n in (1, 2, 3, 7, 8)}
    assert _streaks(days, today) == {"current_days": 3, "longest_days": 3, "active_days_28": 5}
    assert _streaks(set(), today)["current_days"] == 0


async def test_api_endpoint() -> None:
    async with Client(build_server()) as client:
        goal_id, _ = await goal_with_target(client, None)
    with TestClient(create_app()) as http:
        body = http.get(f"/api/goals/{goal_id}/progress").json()
        assert body["series"][-1]["day"] == date.today().isoformat()
        assert http.get("/api/goals/999/progress").status_code == 404
