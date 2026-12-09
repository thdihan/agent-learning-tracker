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


def test_learner_builds_sections_and_topics_stay_atomic() -> None:
    gid, topics = active_goal()
    with TestClient(create_app()) as client:
        mid = client.post(f"/api/goals/{gid}/modules", json={"title": "Networking"}).json()["id"]
        sec = client.post(f"/api/modules/{mid}/sections", json={"section": {"title": "Drivers"}})
        assert sec.status_code == 200, sec.text
        sid = sec.json()["id"]
        assert sec.json()["kind"] == "section"
        tid = client.post(
            f"/api/modules/{mid}/topics", json={"topic": {"title": "Bridges", "est_hours": 1}, "parent_topic_id": sid}
        ).json()["id"]
        # A topic is atomic: nothing goes inside it.
        inside = client.post(
            f"/api/modules/{mid}/topics", json={"topic": {"title": "Ports", "est_hours": 1}, "parent_topic_id": tid}
        )
        assert inside.status_code == 400 and "atomic" in inside.json()["detail"]
        sub = client.post(
            f"/api/modules/{mid}/sections", json={"section": {"title": "Overlay"}, "parent_section_id": sid}
        )
        assert sub.status_code == 200
        deeper = client.post(
            f"/api/modules/{mid}/sections",
            json={"section": {"title": "Too deep"}, "parent_section_id": sub.json()["id"]},
        )
        assert deeper.status_code == 400 and "two levels" in deeper.json()["detail"]
        drivers = tree(client, gid)["modules"][2]["topics"][0]
        assert drivers["kind"] == "section" and drivers["est_hours"] == 1 and drivers["topic_count"] == 1
        assert [(c["kind"], c["title"]) for c in drivers["children"]] == [("topic", "Bridges"), ("section", "Overlay")]
        # A section only takes a title and description.
        assert client.patch(f"/api/topics/{sid}", json={"est_hours": 2}).status_code == 400
        # Removing a section removes the topics under it.
        assert client.post(f"/api/topics/{sid}/remove").status_code == 200
        assert tree(client, gid)["modules"][2]["topics"] == []
        for _ in range(5):
            undo(client)
        assert len(tree(client, gid)["modules"]) == 2


def test_split_puts_smaller_topics_in_place_and_undo_puts_the_topic_back() -> None:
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
        assert titles(t)[0] == ["Layers", "Building", "Volumes"]
        assert [x["mastery"] for x in t["modules"][0]["topics"][:2]] == [2, 2]
        assert t["coverage_pct"] == before
        undo(client)
        t = tree(client, gid)
        assert titles(t)[0] == ["Images", "Volumes"]
        assert t["modules"][0]["topics"][0]["mastery"] == 2
        assert t["coverage_pct"] == before


def test_agents_still_cannot_edit_an_active_roadmap_directly() -> None:
    gid, _ = active_goal()
    with session_scope() as s, __import__("pytest").raises(services.DomainError):
        services.set_goal_structure(s, gid, [])


# --- Phase D: today's plan by hand ----------------------------------------------------------


def plan(client: TestClient, gid: int) -> dict[str, Any] | None:
    return client.get(f"/api/goals/{gid}/plan").json()


def test_add_a_roadmap_topic_to_today_builds_a_block_from_the_topic() -> None:
    gid, topics = active_goal(hours=1.5)
    with TestClient(create_app()) as client:
        assert [c["title"] for c in client.get(f"/api/goals/{gid}/plan/candidates").json()] == [
            "Images",
            "Volumes",
            "Services",
        ]
        res = client.post(f"/api/goals/{gid}/plan/topics", json={"topic_id": topics["Images"]})
        assert res.status_code == 200, res.text
        block = res.json()["blocks"][0]
        assert block["title"] == "Images" and block["minutes"] == 90 and block["mode"] == "learn"
        assert block["topic_id"] == topics["Images"] and block["reason"] == "Added by you from the roadmap"
        assert len(block["steps"]) >= 3 and block["deliverable"]
        # Once in, a topic is not a candidate and is not added twice.
        assert "Images" not in [c["title"] for c in client.get(f"/api/goals/{gid}/plan/candidates").json()]
        again = client.post(f"/api/goals/{gid}/plan/topics", json={"topic_id": topics["Images"]})
        assert again.status_code == 400 and "already" in again.json()["detail"]
        assert actions(client)[0]["actor"] == "you"
        # Undo removes the plan it started.
        undo(client)
        assert plan(client, gid) is None


def test_a_section_is_not_added_whole() -> None:
    gid, _topics = active_goal()
    with TestClient(create_app()) as client:
        mid = tree(client, gid)["modules"][0]["id"]
        sid = client.post(f"/api/modules/{mid}/sections", json={"section": {"title": "Basics"}}).json()["id"]
        res = client.post(f"/api/goals/{gid}/plan/topics", json={"topic_id": sid})
        assert res.status_code == 400 and "section" in res.json()["detail"]


def test_learner_writes_and_edits_a_plan_with_warnings_instead_of_refusals() -> None:
    gid, topics = active_goal()
    with TestClient(create_app()) as client:
        started = client.post(f"/api/goals/{gid}/plan/start", json={"hours": 1}).json()
        assert started["blocks"] == [] and started["hours"] == 1
        pid = started["id"]
        # A learn block with no steps or sources: an agent would be refused, the learner is advised.
        res = client.post(f"/api/plans/{pid}/blocks", json={"title": "Read the docs", "minutes": 30, "start": "19:00"})
        assert res.status_code == 200, res.text
        warnings = res.json()["warnings"]
        assert any("steps" in w for w in warnings) and any("study from" in w for w in warnings)
        assert any("add up to 30 min" in w for w in warnings)
        res = client.post(f"/api/plans/{pid}/blocks", json={"title": "Try volumes", "minutes": 30, "mode": "practice"})
        second = res.json()["blocks"][1]
        assert second["start"] == "19:30"  # right after the first
        bid = res.json()["blocks"][0]["id"]
        edited = client.patch(
            f"/api/plan-blocks/{bid}",
            json={"title": "Read the image docs", "steps": ["Skim", "Try"], "topic_id": topics["Images"]},
        ).json()
        assert edited["blocks"][0]["title"] == "Read the image docs" and edited["blocks"][0]["steps"] == ["Skim", "Try"]
        bad = client.patch(f"/api/plan-blocks/{bid}", json={"start": "7pm"})
        assert bad.status_code == 422
        assert client.patch(f"/api/plan-blocks/{bid}", json={"topic_id": 99999}).status_code == 400
        client.post(f"/api/plan-blocks/{second['id']}/move", json={"direction": "up"})
        assert [b["title"] for b in plan(client, gid)["blocks"]] == ["Try volumes", "Read the image docs"]
        client.patch(f"/api/plans/{pid}", json={"summary": "Images tonight", "hours": 2})
        assert plan(client, gid)["summary"] == "Images tonight"
        client.post(f"/api/plan-blocks/{second['id']}/remove")
        assert [b["title"] for b in plan(client, gid)["blocks"]] == ["Read the image docs"]
        undo(client)
        assert len(plan(client, gid)["blocks"]) == 2


def test_learner_edits_an_agent_plan_and_undo_restores_the_agents_version() -> None:
    gid, topics = active_goal()
    with session_scope() as s:
        p = services.create_daily_plan(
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
        bid = services.plan_dict(s, p)["blocks"][0]["id"]
    with TestClient(create_app()) as client:
        client.patch(f"/api/plan-blocks/{bid}", json={"title": "Volumes, my way", "minutes": 45})
        assert plan(client, gid)["blocks"][0]["title"] == "Volumes, my way"
        undo(client)
        assert plan(client, gid)["blocks"][0]["title"] == "Volumes"


# --- Phase E: logs and mastery by hand ------------------------------------------------------


def test_learner_logs_by_hand_and_sets_any_level() -> None:
    gid, topics = active_goal()
    with TestClient(create_app()) as client:
        res = client.post(
            f"/api/goals/{gid}/logs",
            json={
                "raw_text": "Built a multi-stage image and shipped it",
                "hours": 2,
                # Straight to applied without a project, which an agent may not do.
                "levels": [
                    {"topic_id": topics["Images"], "level": 3, "evidence_kind": "code"},
                    {"topic_id": topics["Volumes"], "level": 1},
                ],
            },
        )
        assert res.status_code == 200, res.text
        assert [(a["from"], a["to"]) for a in res.json()["applied"]] == [(0, 3), (0, 1)]
        log = client.get(f"/api/goals/{gid}/logs").json()[0]
        assert log["status"] == "matched" and all(m["set_by"] == "you" for m in log["matches"])
        assert actions(client)[0]["actor"] == "you"
        assert tree(client, gid)["coverage_pct"] > 0
        # Lowering is the learner's call too.
        client.post(f"/api/goals/{gid}/logs", json={"levels": [{"topic_id": topics["Images"], "level": 1}]})
        t = tree(client, gid)
        assert t["modules"][0]["topics"][0]["mastery"] == 1
        assert client.get(f"/api/goals/{gid}/logs").json()[0]["raw_text"].startswith("Set by hand:")
        undo(client)
        assert tree(client, gid)["modules"][0]["topics"][0]["mastery"] == 3
        undo(client)
        assert tree(client, gid)["coverage_pct"] == 0
        assert client.get(f"/api/goals/{gid}/logs").json() == []


def test_words_only_log_waits_and_the_learner_can_set_its_levels_later() -> None:
    gid, topics = active_goal()
    with TestClient(create_app()) as client:
        client.post(f"/api/goals/{gid}/logs", json={"raw_text": "Read about compose files"})
        log = client.get(f"/api/goals/{gid}/logs").json()[0]
        assert log["status"] == "waiting"
        res = client.post(f"/api/logs/{log['id']}/levels", json=[{"topic_id": topics["Services"], "level": 1}])
        assert res.status_code == 200, res.text
        assert client.get(f"/api/goals/{gid}/logs").json()[0]["status"] == "matched"
        undo(client)
        assert client.get(f"/api/goals/{gid}/logs").json()[0]["status"] == "waiting"


def test_learner_log_rules_that_still_hold() -> None:
    gid, topics = active_goal()
    with TestClient(create_app()) as client:
        assert client.post(f"/api/goals/{gid}/logs", json={}).status_code == 400
        twice = [{"topic_id": topics["Images"], "level": 1}, {"topic_id": topics["Images"], "level": 2}]
        assert client.post(f"/api/goals/{gid}/logs", json={"levels": twice}).status_code == 400
        assert (
            client.post(f"/api/goals/{gid}/logs", json={"levels": [{"topic_id": 999, "level": 1}]}).status_code == 400
        )
        future = {"raw_text": "x", "day": "2999-01-01"}
        assert client.post(f"/api/goals/{gid}/logs", json=future).status_code == 400
        # Nothing was stored by the refused calls.
        assert client.get(f"/api/goals/{gid}/logs").json() == []


# --- Phase F: resources and notes by hand ---------------------------------------------------


def test_learner_pastes_text_and_links_and_unlinks_a_resource() -> None:
    gid, _ = active_goal()
    with TestClient(create_app()) as client:
        res = client.post(
            "/api/resources/text", json={"title": "Course outline", "text": "# Week 1\nImages\n# Week 2\nVolumes"}
        )
        assert res.status_code == 200, res.text
        rid = res.json()["id"]
        assert actions(client)[0]["actor"] == "you"
        assert client.get(f"/api/goals/{gid}/resources").json() == []
        client.post(f"/api/resources/{rid}/goal", json={"goal_id": gid})
        assert [r["id"] for r in client.get(f"/api/goals/{gid}/resources").json()] == [rid]
        client.post(f"/api/resources/{rid}/goal", json={"goal_id": None})
        assert client.get(f"/api/goals/{gid}/resources").json() == []
        undo(client)
        assert [r["id"] for r in client.get(f"/api/goals/{gid}/resources").json()] == [rid]
        undo(client)
        undo(client)
        assert client.get("/api/resources").json() == []


def test_uploads_are_checked_by_name_and_by_content() -> None:
    gid, _ = active_goal()
    with TestClient(create_app()) as client:
        ok = client.post(
            f"/api/resources/upload?name=../../notes.md&goal_id={gid}", content=b"# Pods\nA pod is a group."
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["location"] == "inbox:notes.md"  # the path was flattened into the inbox
        fake_pdf = client.post("/api/resources/upload?name=book.pdf", content=b"<html>not a pdf</html>")
        assert fake_pdf.status_code == 400 and "does not look like a PDF" in fake_pdf.json()["detail"]
        exe = client.post("/api/resources/upload?name=run.exe", content=b"MZ")
        assert exe.status_code == 400
        binary = client.post("/api/resources/upload?name=x.txt", content=b"\xff\xfe\x00bad")
        assert binary.status_code == 400
        again = client.post("/api/resources/upload?name=notes.md", content=b"# Other\ntext")
        assert again.json()["location"] == "inbox:notes-2.md"  # never overwrites a file


def test_upload_size_is_capped(monkeypatch: Any) -> None:
    monkeypatch.setenv("LT_MAX_RESOURCE_MB", "1")
    from learning_tracker.config import get_settings

    get_settings.cache_clear()
    with TestClient(create_app()) as client:
        big = client.post("/api/resources/upload?name=big.txt", content=b"a" * 1_000_001)
        assert big.status_code == 413


def test_learner_writes_a_note_sheet_and_a_diagram_and_can_undo() -> None:
    _, topics = active_goal()
    tid = topics["Images"]
    with TestClient(create_app()) as client:
        assert client.get(f"/api/notes/{tid}").status_code != 200
        res = client.put(f"/api/notes/{tid}", json={"markdown": "# Images\n\nLayers stack.\n"})
        assert res.status_code == 200, res.text
        assert "Layers stack." in client.get(f"/api/notes/{tid}").json()["markdown"]
        svg = '<svg width="10" height="10"><script>alert(1)</script><rect width="10" height="10"/></svg>'
        asset = client.post(f"/api/notes/{tid}/assets", json={"name": "layers", "svg": svg})
        assert asset.status_code == 200, asset.text
        from learning_tracker.config import get_settings

        sheet_dir = client.get(f"/api/notes/{tid}").json()["dir"]
        on_disk = (get_settings().notes_dir / sheet_dir / asset.json()["path"]).read_text()
        assert "<rect" in on_disk and "script" not in on_disk  # sanitized like an agent's
        bad = client.post(f"/api/notes/{tid}/assets", json={"name": "x", "svg": "<html></html>"})
        assert bad.status_code == 400
        assert all(a["actor"] == "you" for a in actions(client)[:2])
        undo(client)
        undo(client)
        assert client.get(f"/api/notes/{tid}").status_code != 200


def test_settings_change_by_hand_and_undo() -> None:
    with TestClient(create_app()) as client:
        before = client.get("/api/profile").json()
        res = client.patch("/api/profile", json={"name": "Sam", "default_hours": 3, "timezone": "Asia/Dhaka"})
        assert res.status_code == 200, res.text
        assert res.json()["name"] == "Sam" and res.json()["timezone"] == "Asia/Dhaka"
        assert actions(client)[0]["actor"] == "you"
        assert client.patch("/api/profile", json={"timezone": "Mars/Base"}).status_code == 422
        assert client.patch("/api/profile", json={"default_hours": 0}).status_code == 422
        undo(client)
        after = client.get("/api/profile").json()
        assert (after["name"], after["default_hours"], after["timezone"]) == (
            before["name"],
            before["default_hours"],
            before["timezone"],
        )


def test_a_topic_in_a_section_splits_into_siblings() -> None:
    gid, _topics = active_goal(hours=2)
    with TestClient(create_app()) as client:
        mid = tree(client, gid)["modules"][0]["id"]
        sid = client.post(f"/api/modules/{mid}/sections", json={"section": {"title": "Images in depth"}}).json()["id"]
        for title in ("Layers", "Building"):
            client.post(
                f"/api/modules/{mid}/topics", json={"topic": {"title": title, "est_hours": 1}, "parent_topic_id": sid}
            )
        section = tree(client, gid)["modules"][0]["topics"][2]
        layers = section["children"][0]["id"]
        with session_scope() as s:
            from learning_tracker.models import Mastery, MasteryEvent, Topic

            t = s.get(Topic, layers)
            assert t is not None
            t.est_hours = 3  # an agent's older roadmap can hold topics over today's limit
            s.add(t)
            s.add(MasteryEvent(topic_id=layers, level=Mastery.INTRODUCED, day=services.today(s)))
        res = client.post(
            f"/api/topics/{layers}/split",
            json={
                "parts": [
                    {"title": "Layers: theory", "est_hours": 1.5},
                    {"title": "Layers: practice", "est_hours": 1.5},
                ]
            },
        )
        assert res.status_code == 200, res.text
        assert res.json()["id"] == sid
        subs = tree(client, gid)["modules"][0]["topics"][2]["children"]
        assert [x["title"] for x in subs] == ["Layers: theory", "Layers: practice", "Building"]
        assert [x["mastery"] for x in subs[:2]] == [1, 1]
        assert actions(client)[0]["summary"] == "You split 'Layers' into 2 parts"
        undo(client)
        subs = tree(client, gid)["modules"][0]["topics"][2]["children"]
        assert [x["title"] for x in subs] == ["Layers", "Building"]
