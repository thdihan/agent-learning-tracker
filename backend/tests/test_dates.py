"""Target dates: module dates and their warnings, set_target_dates and undo, the overview's dates,
`due:` plan candidates, the timeline by hand, and the calendar feed."""

from datetime import date, timedelta

from fastapi.testclient import TestClient
from mcp import Client
from test_logs import active_goal, match
from test_mcp_tools import call, call_error

from learning_tracker.app import create_app
from learning_tracker.mcp_server import build_server

TODAY = date.today()


def day(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


async def modules(client: Client, goal_id: int) -> dict[str, int]:
    tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
    return {m["title"]: m["id"] for m in tree["modules"]}


async def test_dates_warnings_and_undo() -> None:
    async with Client(build_server()) as client:
        goal_id, _t = await active_goal(client)
        m = await modules(client, goal_id)
        msg = await call_error(
            client, "set_target_dates", {"goal_id": goal_id, "learner_agreed": False, "goal": day(30)}
        )
        assert "only after the learner agreed" in msg

        out = await call(
            client,
            "set_target_dates",
            {
                "goal_id": goal_id,
                "learner_agreed": True,
                "goal": day(20),
                "modules": [
                    {"module_id": m["Containers"], "date": day(25)},  # after the goal, and after the next one
                    {"module_id": m["Orchestration"], "date": day(10)},
                ],
            },
        )
        rows = {r["title"]: r for r in out["modules"]}
        assert any("after the goal's target date" in w for w in rows["Containers"]["warnings"])
        assert any("due before 'Containers'" in w for w in rows["Orchestration"]["warnings"])
        assert rows["Orchestration"]["hours_left"] == 8 and rows["Orchestration"]["days_left"] == 10
        assert out["needs_a_date"] == []
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert tree["modules"][0]["target_date"] == day(25)

        # A past date with work left is overdue; clearing a date puts the module back on the list.
        out = await call(
            client,
            "set_target_dates",
            {"goal_id": goal_id, "learner_agreed": True, "modules": [{"module_id": m["Containers"], "date": day(-2)}]},
        )
        assert "overdue: it was due 2 days ago" in {r["title"]: r for r in out["modules"]}["Containers"]["warnings"]

        # Undo goes one call back at a time, putting every date it changed back.
        await call(client, "undo_last_action", {"confirm": True})
        assert (await call(client, "get_timeline", {"goal_id": goal_id}))["modules"][0]["target_date"] == day(25)
        await call(client, "undo_last_action", {"confirm": True})
        t = await call(client, "get_timeline", {"goal_id": goal_id})
        assert t["target_date"] is None and all(r["target_date"] is None for r in t["modules"])
        assert [x["kind"] for x in t["needs_a_date"]] == ["goal", "module", "module"]


async def test_overview_dates_and_due_candidates() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        m = await modules(client, goal_id)
        await call(
            client,
            "submit_log",
            {"goal_id": goal_id, "raw_text": "images", "matches": [match(t["Images"], 1)]},
        )
        await call(
            client,
            "set_target_dates",
            {
                "goal_id": goal_id,
                "learner_agreed": True,
                "modules": [{"module_id": m["Orchestration"], "date": day(5)}],
            },
        )
        overview = await call(client, "get_overview", {})
        assert overview["dates"]["due"] == [
            {
                "kind": "module",
                "id": m["Orchestration"],
                "title": "Orchestration",
                "goal_id": goal_id,
                "goal_title": "Learn Docker",
                "date": day(5),
                "days_left": 5,
            }
        ]
        assert overview["dates"]["needs_a_date"] == 2  # the goal and Containers

        cands = await call(client, "get_plan_candidates", {"goal_id": goal_id})
        reasons = {c["path"]: c["reason"] for c in cands["candidates"]}
        assert reasons["Orchestration › Pods"] == "due: its module 'Orchestration' is due in 5 days"
        order = [c["path"] for c in cands["candidates"]]
        # Pods outranks the unstarted Bridge that comes earlier in the roadmap.
        assert order.index("Orchestration › Pods") < order.index("Containers › Networking › Bridge")


async def test_by_hand_and_calendar_feed() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        m = await modules(client, goal_id)
        await call(
            client,
            "create_daily_plan",
            {
                "goal_id": goal_id,
                "hours": 1,
                "window": "19:00-20:00",
                "blocks": [
                    {
                        "title": "Layers, caching; and \\ escapes",
                        "minutes": 60,
                        "mode": "learn",
                        "topic_id": t["Images"],
                        "start": "19:00",
                        "steps": ["Read the chapter", "Build an image"],
                        "sources": [{"title": "Docker docs: images", "note": "", "url": "https://docs.docker.com"}],
                        "deliverable": "An image",
                    }
                ],
            },
        )
    with TestClient(create_app()) as http:
        res = http.put(
            f"/api/goals/{goal_id}/dates",
            json={"goal": day(40), "modules": [{"module_id": m["Containers"], "date": day(12)}]},
        )
        assert res.status_code == 200, res.text
        assert http.get("/api/actions").json()[0]["summary"] == "You set 2 dates on 'Learn Docker'"
        assert http.get(f"/api/goals/{goal_id}/timeline").json()["target_date"] == day(40)
        assert http.put(f"/api/goals/{goal_id}/dates", json={}).status_code == 400

        assert http.get("/api/calendar").json()["exists"] is False
        made = http.post("/api/calendar/key").json()
        assert made["exists"] and made["path"].startswith("/calendar/cal_")
        feed = http.get(made["path"])
        assert feed.status_code == 200 and feed.headers["content-type"].startswith("text/calendar")
        text = feed.text
        lines = text.split("\r\n")
        assert lines[0] == "BEGIN:VCALENDAR" and text.endswith("END:VCALENDAR\r\n")
        assert all(len(x.encode()) <= 75 for x in lines)
        unfolded = text.replace("\r\n ", "")
        assert r"SUMMARY:Layers\, caching\; and \\ escapes" in unfolded
        start = (date.today()).strftime("%Y%m%d")
        assert f"DTSTART:{start}T190000Z" in unfolded  # the test profile's time zone is UTC
        assert f"DTEND:{start}T200000Z" in unfolded
        assert f"DTSTART;VALUE=DATE:{(TODAY + timedelta(days=12)).strftime('%Y%m%d')}" in unfolded
        assert "SUMMARY:Module due: Containers" in unfolded and "SUMMARY:Target: Learn Docker" in unfolded
        assert unfolded.count("BEGIN:VEVENT") == unfolded.count("END:VEVENT") == 3

        # A new key ends the old link; revoking ends the feed.
        again = http.post("/api/calendar/key").json()
        assert http.get(made["path"]).status_code == 404
        assert http.get(again["path"]).status_code == 200
        assert http.delete("/api/calendar/key").json() == {"revoked": True}
        assert http.get(again["path"]).status_code == 404
        assert http.get("/calendar/nonsense.ics").status_code == 404


def test_feed_folding_keeps_characters_whole() -> None:
    from learning_tracker.calendar_feed import _fold

    line = "SUMMARY:" + "é" * 60
    parts = _fold(line)
    assert all(len(p.encode()) <= 75 for p in parts)
    assert "".join(p[1:] if i else p for i, p in enumerate(parts)) == line
