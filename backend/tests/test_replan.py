"""Re-plan when behind: the options, the replan proposal with set_target_date, the overview's offer
and its quiet week, re-planning by hand with undo, and the How I learn page."""

from datetime import date, timedelta

from fastapi.testclient import TestClient
from mcp import Client
from test_logs import active_goal, match
from test_mcp_tools import call, call_error

from learning_tracker import ai_plan, quiz
from learning_tracker.app import create_app
from learning_tracker.db import session_scope
from learning_tracker.mcp_server import build_server

TODAY = date.today()


def day(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


async def behind_goal(client: Client, target_in_days: int = 56) -> tuple[int, dict[str, int]]:
    """Images started today (1 h covered a week), 15 h left, target in eight weeks: behind."""
    goal_id, t = await active_goal(client)
    await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "images", "matches": [match(t["Images"], 1)]})
    await call(client, "set_target_dates", {"goal_id": goal_id, "learner_agreed": True, "goal": day(target_in_days)})
    return goal_id, t


async def test_options_cut_order_and_protected_topics() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await behind_goal(client)
        out = await call(client, "get_replan_options", {"goal_id": goal_id})
        assert out["behind"] and out["offer"] and out["status"] == "behind"
        assert out["sentence"].startswith(f"At {out['hours_per_week']:g} h a week you would finish around")
        move = out["move_date"]
        assert move["possible"] and date.fromisoformat(move["new_target"]).weekday() == 6  # a Sunday
        assert date.fromisoformat(move["new_target"]) >= date.fromisoformat(out["projected_finish"])
        assert move["keep_date_hours_per_week"] == out["needed_hours_per_week"]

        # The latest module goes first; one cut is enough to fit, and coverage goes up.
        cut = out["cut_topics"]
        assert [x["title"] for x in cut["topics"]] == ["Pods"] and cut["fits"]
        assert cut["coverage_after"] > cut["coverage_before"]

        # A topic in an open focus is never cut, nor a started one: the cut moves to earlier topics.
        await call(
            client,
            "create_focus",
            {"goal_id": goal_id, "picks": [{"kind": "topic", "id": t["Pods"]}], "learner_asked": True},
        )
        cut = (await call(client, "get_replan_options", {"goal_id": goal_id}))["cut_topics"]
        titles = [x["title"] for x in cut["topics"]]
        assert "Pods" not in titles and "Images" not in titles
        assert titles == ["Bridge", "Ports"] and not cut["fits"] and "move the date as well" in cut["reason"]
        assert cut["protected"] == 2


async def test_replan_proposal_and_quiet_week() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await behind_goal(client)
        assert (await call(client, "get_overview", {}))["goals"][0]["replan_offer"] is True

        args = {
            "goal_id": goal_id,
            "title": "Move the date",
            "reason": "You are behind pace.",
            "kind": "replan",
            "changes": [{"op": "set_target_date", "target_date": day(140)}],
        }
        proposal = await call(client, "propose_goal_change", args)
        assert proposal["kind"] == "replan"
        assert proposal["changes"] == [f"Move the target date from {day(56)} to {day(140)}"]
        # While it waits, the overview does not offer another.
        assert (await call(client, "get_overview", {}))["goals"][0]["replan_offer"] is False
        await call(
            client,
            "resolve_proposal",
            {"proposal_id": proposal["id"], "approve": False, "learner_confirmed": True, "note": "not now"},
        )
        # Rejected: a quiet week before agents bring it up again.
        assert (await call(client, "get_overview", {}))["goals"][0]["replan_offer"] is False
        assert (await call(client, "get_replan_options", {"goal_id": goal_id}))["offer"] is False

        bad = {**args, "title": "Back in time", "changes": [{"op": "set_target_date", "target_date": day(-1)}]}
        assert "not in the future" in await call_error(client, "propose_goal_change", bad)

        both = {
            **args,
            "title": "Move the date and cut Pods",
            "learner_requested": True,
            "changes": [
                {"op": "set_target_date", "target_date": day(70)},
                {"op": "remove_topic", "topic_id": t["Pods"]},
            ],
        }
        proposal = await call(client, "propose_goal_change", both)
        await call(
            client, "resolve_proposal", {"proposal_id": proposal["id"], "approve": True, "learner_confirmed": True}
        )
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert tree["target_date"] == day(70)
        assert "Pods" not in str(tree["modules"])


async def test_replan_by_hand_with_undo() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await behind_goal(client)
    with TestClient(create_app()) as http:
        opts = http.get(f"/api/goals/{goal_id}/replan").json()
        assert opts["cut_topics"]["topics"][0]["id"] == t["Pods"]
        assert http.post(f"/api/goals/{goal_id}/replan", json={}).status_code == 400
        assert http.post(f"/api/goals/{goal_id}/replan", json={"target_date": day(-3)}).status_code == 400

        res = http.post(
            f"/api/goals/{goal_id}/replan", json={"target_date": day(90), "cut_topic_ids": [t["Pods"], t["Images"]]}
        )
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["warnings"] == ["'Images' was started; its history is kept."]
        assert http.get("/api/actions").json()[0]["summary"].startswith("You re-planned 'Learn Docker': target date")
        tree = http.get(f"/api/goals/{goal_id}/tree").json()
        assert tree["target_date"] == day(90) and "Pods" not in str(tree["modules"])
        assert tree["version"] == 2

        newest = http.get("/api/actions/undo").json()["action"]["id"]
        assert http.post("/api/actions/undo", json={"action_id": newest}).status_code == 200
        tree = http.get(f"/api/goals/{goal_id}/tree").json()
        assert tree["target_date"] == day(56) and "Pods" in str(tree["modules"]) and tree["version"] == 1


async def test_how_i_learn_reaches_agents_and_ai() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        msg = await call_error(client, "update_preferences", {"changes": {"how_i_learn": "# Mine"}})
        assert "add_learning_note" in msg
    with TestClient(create_app()) as http:
        res = http.patch("/api/profile", json={"how_i_learn": "## What works for me\nShort blocks."})
        assert res.status_code == 200
        assert http.get("/api/actions").json()[0]["summary"] == "You updated your settings: how i learn"
        assert http.patch("/api/profile", json={"how_i_learn": "x" * 4001}).status_code == 422
    async with Client(build_server()) as client:
        assert "Short blocks." in (await call(client, "get_overview", {}))["profile"]["how_i_learn"]
        assert "after they agreed" in await call_error(
            client, "add_learning_note", {"text": "Evenings work", "learner_agreed": False}
        )
        out = await call(
            client, "add_learning_note", {"text": "Short evening blocks work better", "learner_agreed": True}
        )
        page = out["how_i_learn"]
        assert page.startswith("## What works for me\nShort blocks.\n\n## Noticed by your agent\n- ")
        assert page.endswith(": Short evening blocks work better")
        await call(client, "add_learning_note", {"text": "Quizzes help", "learner_agreed": True})
        assert (await call(client, "get_overview", {}))["profile"]["how_i_learn"].count("## Noticed by your agent") == 1

        await call(client, "undo_last_action", {"confirm": True})
        await call(client, "undo_last_action", {"confirm": True})
        assert (await call(client, "get_overview", {}))["profile"][
            "how_i_learn"
        ] == "## What works for me\nShort blocks."

    with session_scope() as s:
        ctx = ai_plan.build_context(s, goal_id, ai_plan.PlanRequest(hours=1))
        assert ctx["how_i_learn"] == "## What works for me\nShort blocks."
        assert "how_i_learn" in ai_plan.system_prompt()
        text = quiz.build_context(s, t["Images"], "Images are layers.")
        assert text.endswith(
            "The learner says about how they learn (follow it where it fits a quiz):\n" + ctx["how_i_learn"]
        )
