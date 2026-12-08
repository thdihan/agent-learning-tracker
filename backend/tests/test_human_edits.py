"""The learner does by hand, on the dashboard, what an agent does through MCP tools."""

from typing import Any

from fastapi.testclient import TestClient
from test_mcp_tools import deep

from learning_tracker import services
from learning_tracker.app import create_app
from learning_tracker.db import session_scope
from learning_tracker.models import PlanMode
from learning_tracker.services import BlockIn, TopicIn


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


# --- Phases B/C: atomic topics, and the roadmap by hand -------------------------------------


def undo(client: TestClient) -> dict[str, Any]:
    preview = client.get("/api/actions/undo").json()
    res = client.post("/api/actions/undo", json={"action_id": preview["action"]["id"]})
    assert res.status_code == 200, res.text
    return res.json()


def tree(client: TestClient, gid: int) -> dict[str, Any]:
    return client.get(f"/api/goals/{gid}/tree").json()


def titles(t: dict[str, Any]) -> list[list[str]]:
    return [[x["title"] for x in m["topics"]] for m in t["modules"]]


def test_topics_are_at_most_two_hours_by_default(monkeypatch: Any) -> None:
    monkeypatch.setenv("LT_MAX_TOPIC_HOURS", "2")
    from learning_tracker.config import get_settings

    get_settings.cache_clear()
    gaps = services.topic_gaps(TopicIn.model_validate(deep({"title": "Big", "est_hours": 3})), "M › Big")
    assert any("at most 2 h" in g for g in gaps)
    gid, topics = active_goal()
    with TestClient(create_app()) as client:
        res = client.patch(f"/api/topics/{topics['Images']}", json={"est_hours": 2.5})
        assert res.status_code == 400 and "at most 2 h" in res.json()["detail"]
        assert tree(client, gid)["max_topic_hours"] == 2


def test_the_demo_roadmap_fits_the_default_topic_size(monkeypatch: Any) -> None:
    monkeypatch.setenv("LT_MAX_TOPIC_HOURS", "2")
    from learning_tracker import demo
    from learning_tracker.config import get_settings

    get_settings.cache_clear()
    demo.seed_demo()
    with session_scope() as s:
        for goal in services.list_goals(s):
            assert not [g for g in services.stored_gaps(s, goal.id or 0) if "too big" in g]


def test_learner_builds_a_roadmap_by_hand_and_approves_it() -> None:
    with TestClient(create_app()) as client:
        gid = client.post("/api/goals", json={"title": "Learn Rust", "hours_per_week": 5}).json()["id"]
        mid = client.post(f"/api/goals/{gid}/modules", json={"title": "Basics"}).json()["id"]
        # Approval needs a topic.
        assert client.post(f"/api/goals/{gid}/approve").status_code == 400
        added = client.post(f"/api/modules/{mid}/topics", json={"topic": {"title": "Ownership", "est_hours": 1.5}})
        assert added.status_code == 200
        assert "add a description (what it is and why it matters)" in added.json()["warnings"]
        approved = client.post(f"/api/goals/{gid}/approve").json()
        assert approved["status"] == "active" and approved["warnings"]  # detail is advice for the learner
        assert all(a["actor"] == "you" for a in actions(client)[:4])
        undo(client)
        assert tree(client, gid)["status"] == "draft"


def test_learner_edits_an_active_roadmap_directly_and_can_undo_it() -> None:
    gid, topics = active_goal()
    with TestClient(create_app()) as client:
        version = tree(client, gid)["version"]
        res = client.patch(f"/api/topics/{topics['Images']}", json={"title": "Images and layers", "concepts": ["a"]})
        assert res.status_code == 200
        t = tree(client, gid)
        assert t["version"] == version + 1
        assert titles(t)[0][0] == "Images and layers"
        assert t["modules"][0]["topics"][0]["id"] == topics["Images"]  # ids stay, so plans and notes stay linked
        history = client.get(f"/api/goals/{gid}/history").json()
        assert any("Edited by you" in str(h) for h in history)
        undo(client)
        t = tree(client, gid)
        assert t["version"] == version and titles(t)[0][0] == "Images"


def test_learner_reorders_and_removes_modules_and_topics() -> None:
    gid, topics = active_goal()
    with TestClient(create_app()) as client:
        mods = tree(client, gid)["modules"]
        assert client.post(f"/api/topics/{topics['Volumes']}/move", json={"direction": "up"}).status_code == 200
        assert titles(tree(client, gid))[0] == ["Volumes", "Images"]
        assert client.post(f"/api/topics/{topics['Volumes']}/move", json={"direction": "up"}).status_code == 400
        client.post(f"/api/modules/{mods[1]['id']}/move", json={"direction": "up"})
        assert [m["title"] for m in tree(client, gid)["modules"]] == ["Compose", "Containers"]
        client.post(f"/api/modules/{mods[1]['id']}/remove")
        assert [m["title"] for m in tree(client, gid)["modules"]] == ["Containers"]
        client.post(f"/api/topics/{topics['Images']}/remove")
        # The last topic of an active roadmap stays.
        last = client.post(f"/api/topics/{topics['Volumes']}/remove")
        assert last.status_code == 400
        undo(client)
        undo(client)
        assert [m["title"] for m in tree(client, gid)["modules"]] == ["Compose", "Containers"]


def test_learner_adds_a_module_and_subtopics_and_undo_removes_them() -> None:
    gid, topics = active_goal()
    with TestClient(create_app()) as client:
        mid = client.post(f"/api/goals/{gid}/modules", json={"title": "Networking"}).json()["id"]
        tid = client.post(f"/api/modules/{mid}/topics", json={"topic": {"title": "Bridges", "est_hours": 1}}).json()[
            "id"
        ]
        sub = client.post(
            f"/api/modules/{mid}/topics", json={"topic": {"title": "Ports", "est_hours": 1}, "parent_topic_id": tid}
        )
        assert sub.status_code == 200
        deeper = client.post(
            f"/api/modules/{mid}/topics",
            json={"topic": {"title": "Too deep", "est_hours": 1}, "parent_topic_id": sub.json()["id"]},
        )
        assert deeper.status_code == 400
        assert titles(tree(client, gid))[2] == ["Bridges"]
        undo(client)
        undo(client)
        undo(client)
        assert len(tree(client, gid)["modules"]) == 2


def test_split_carries_progress_over_and_undo_puts_the_topic_back() -> None:
    gid, topics = active_goal(hours=2)
    with session_scope() as s:
        from learning_tracker.models import Mastery, MasteryEvent

        s.add(MasteryEvent(topic_id=topics["Images"], level=Mastery.PRACTICED, day=services.today(s)))
    with TestClient(create_app()) as client:
        before = tree(client, gid)["coverage_pct"]
        parts = [
            {"title": "Layers", "est_hours": 1},
            {"title": "Building", "est_hours": 1},
        ]
        assert client.post(f"/api/topics/{topics['Images']}/split", json={"parts": parts[:1]}).status_code == 422
        res = client.post(f"/api/topics/{topics['Images']}/split", json={"parts": parts})
        assert res.status_code == 200, res.text
        t = tree(client, gid)
        images = t["modules"][0]["topics"][0]
        assert [x["title"] for x in images["subtopics"]] == ["Layers", "Building"]
        assert all(x["mastery"] == 2 for x in images["subtopics"])
        assert t["coverage_pct"] == before
        undo(client)
        t = tree(client, gid)
        assert t["modules"][0]["topics"][0]["subtopics"] == []
        assert t["modules"][0]["topics"][0]["mastery"] == 2
        assert t["coverage_pct"] == before


def test_agents_still_cannot_edit_an_active_roadmap_directly() -> None:
    gid, _ = active_goal()
    with session_scope() as s, __import__("pytest").raises(services.DomainError):
        services.set_goal_structure(s, gid, [])
