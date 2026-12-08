"""Several roadmaps at once: they share the learner's daily hours, and can be paused."""

from typing import Any

from fastapi.testclient import TestClient
from test_human_edits import active_goal, undo

from learning_tracker import services
from learning_tracker.app import create_app
from learning_tracker.db import session_scope


def set_hours(hours: float) -> None:
    with session_scope() as s:
        services.update_profile(s, services.ProfileIn(default_hours=hours))


def test_roadmaps_share_the_daily_hours() -> None:
    set_hours(3)
    docker, _ = active_goal()
    python, topics = active_goal()
    with TestClient(create_app()) as client:
        client.post(f"/api/goals/{docker}/plan/start", json={"hours": 2})
        day: dict[str, Any] = client.get("/api/day").json()
        assert (day["hours_per_day"], day["planned_elsewhere"], day["hours_left"]) == (3, 2, 1)

        # A new plan for the second roadmap starts with what is left of the day.
        added = client.post(f"/api/goals/{python}/plan/topics", json={"topic_id": topics["Images"]})
        assert added.status_code == 200, added.text
        plan = client.get(f"/api/goals/{python}/plan").json()
        assert plan["hours"] == 1

        # Going over the day is allowed for the learner, with a warning.
        client.patch(f"/api/plans/{plan['id']}", json={"hours": 2})
        warnings = client.get(f"/api/goals/{python}/plan/warnings").json()
        assert any("comes to 4 h" in w for w in warnings)

        cands = client.get(f"/api/goals/{python}/plan/candidates").json()
        assert isinstance(cands, list)
    with session_scope() as s:
        agent_view = services.plan_candidates(s, docker)
        assert agent_view["day_budget"]["planned_elsewhere"] == 2
        assert services.overview(s, services.get_settings().inbox_dir)["day_budget"]["hours_left"] == 0


def test_when_the_day_is_full_a_new_plan_gets_the_whole_day() -> None:
    set_hours(2)
    docker, _ = active_goal()
    python, _ = active_goal()
    with session_scope() as s:
        services.create_daily_plan(
            s,
            docker,
            2,
            [services.BlockIn(title="Images", minutes=120, mode=services.PlanMode.PRACTICE, steps=["a", "b"])],
        )
        assert services.default_plan_hours(s, python) == 2
        assert services.budget_warning(s, python, 1) is not None


def test_pause_and_resume_a_roadmap() -> None:
    gid, _ = active_goal()
    with TestClient(create_app()) as client:
        res = client.post(f"/api/goals/{gid}/pause", json={"paused": True})
        assert res.status_code == 200, res.text
        goals = client.get("/api/goals").json()
        assert goals[0]["paused"] is True
        assert client.get("/api/actions").json()[0]["actor"] == "you"

        refused = client.post(f"/api/goals/{gid}/plan/start", json={})
        assert refused.status_code == 400 and "paused" in refused.json()["detail"]
        assert client.post(f"/api/goals/{gid}/pause", json={"paused": True}).status_code == 400

        undo(client)
        assert client.get("/api/goals").json()[0]["paused"] is False
        assert client.post(f"/api/goals/{gid}/plan/start", json={}).status_code == 200


def test_a_draft_cannot_be_paused() -> None:
    with session_scope() as s:
        gid = services.create_goal(s, "Draft only").id
    with TestClient(create_app()) as client:
        res = client.post(f"/api/goals/{gid}/pause", json={"paused": True})
        assert res.status_code == 400
