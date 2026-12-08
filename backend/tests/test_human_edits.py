"""The learner does by hand, on the dashboard, what an agent does through MCP tools."""

from typing import Any

from fastapi.testclient import TestClient
from test_mcp_tools import deep

from learning_tracker import services
from learning_tracker.app import create_app
from learning_tracker.db import session_scope
from learning_tracker.models import PlanMode
from learning_tracker.services import BlockIn


def active_goal(hours: float = 2) -> tuple[int, dict[str, int]]:
    """An active goal with two modules; returns its id and topic ids by title."""
    with session_scope() as s:
        goal = services.create_goal(s, "Learn Docker")
        gid = goal.id or 0
        services.set_goal_structure(
            s,
            gid,
            [
                services.ModuleIn.model_validate(
                    deep(
                        {
                            "title": "Containers",
                            "topics": [
                                {"title": "Images", "est_hours": hours},
                                {"title": "Volumes", "est_hours": hours},
                            ],
                        }
                    )
                ),
                services.ModuleIn.model_validate(
                    deep({"title": "Compose", "topics": [{"title": "Services", "est_hours": hours}]})
                ),
            ],
        )
        services.activate_goal(s, gid)
        tree = services.goal_tree(s, gid)
    topics = {t["title"]: t["id"] for m in tree["modules"] for t in m["topics"]}
    return gid, topics


def actions(client: TestClient) -> list[dict[str, Any]]:
    return client.get("/api/actions").json()


# --- Phase A: who made a change, and undo from the dashboard ---------------------------------


def test_dashboard_writes_are_recorded_as_yours_and_agent_writes_as_the_agents() -> None:
    gid, topics = active_goal()
    with session_scope() as s:
        plan = services.create_daily_plan(
            s,
            gid,
            1,
            [
                BlockIn(
                    title="Read about images",
                    minutes=60,
                    topic_id=topics["Images"],
                    steps=["Read", "Try"],
                    sources=[{"title": "Docs"}],
                )
            ],
            PlanMode.LEARN,
        )
        services.record_action(s, "create_daily_plan", "Planned", {"plan_id": plan.id})
        block_id = services.plan_dict(s, plan)["blocks"][0]["id"]
    with TestClient(create_app()) as client:
        assert client.post(f"/api/plan-blocks/{block_id}", json={"status": "done"}).status_code == 200
        latest, earlier = actions(client)[:2]
        assert latest["actor"] == "you" and latest["summary"].startswith("You marked")
        assert earlier["actor"] == "agent"


def test_undo_from_the_dashboard_needs_the_change_you_saw() -> None:
    gid, topics = active_goal()
    with session_scope() as s:
        plan = services.create_daily_plan(
            s,
            gid,
            1,
            [
                BlockIn(
                    title="Volumes", minutes=60, topic_id=topics["Volumes"], steps=["a", "b"], sources=[{"title": "x"}]
                )
            ],
            PlanMode.LEARN,
        )
        block_id = services.plan_dict(s, plan)["blocks"][0]["id"]
    with TestClient(create_app()) as client:
        client.post(f"/api/plan-blocks/{block_id}", json={"status": "skipped"})
        preview = client.get("/api/actions/undo").json()
        assert preview["undoable"] and preview["action"]["actor"] == "you"
        # A stale preview is refused and changes nothing.
        stale = client.post("/api/actions/undo", json={"action_id": preview["action"]["id"] - 1})
        assert stale.status_code == 409
        done = client.post("/api/actions/undo", json={"action_id": preview["action"]["id"]})
        assert done.status_code == 200
        assert client.get(f"/api/goals/{gid}/plan").json()["blocks"][0]["status"] == "todo"
        assert actions(client)[0]["summary"].startswith("You undid")
