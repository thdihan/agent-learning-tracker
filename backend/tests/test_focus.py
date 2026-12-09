"""Sections in the roadmap, roadmap JSON import, and focuses (the learner's short-term goals)."""

from typing import Any

from fastapi.testclient import TestClient
from test_mcp_tools import deep

from learning_tracker import services
from learning_tracker.app import create_app
from learning_tracker.db import session_scope

ROADMAP = {
    "title": "Python for backend",
    "description": "Backend work in Python.",
    "modules": [
        {
            "title": "Python for backend",
            "description": "The language, the way a backend uses it.",
            "milestone": "Ship a small typed service",
            "sections": [
                {
                    "title": "Learn OOP",
                    "description": "Classes the Python way.",
                    "topics": [
                        {"title": "Python classes", "est_hours": 1},
                        {"title": "Constructors", "est_hours": 0.5},
                        {"title": "Class methods", "est_hours": 1},
                    ],
                    "subsections": [
                        {
                            "title": "Dunder methods",
                            "topics": [{"title": "__repr__ and __eq__", "est_hours": 1}],
                        }
                    ],
                },
                {"title": "Typing", "topics": [{"title": "Type hints", "est_hours": 1.5}]},
            ],
        }
    ],
}


def undo(client: TestClient) -> dict[str, Any]:
    preview = client.get("/api/actions/undo").json()
    res = client.post("/api/actions/undo", json={"action_id": preview["action"]["id"]})
    assert res.status_code == 200, res.text
    return res.json()


def imported(client: TestClient, doc: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    """Import the roadmap, approve it, and return the goal id and its tree."""
    res = client.post("/api/roadmaps/import", json=deep(doc or ROADMAP))
    assert res.status_code == 200, res.text
    gid = res.json()["id"]
    assert client.post(f"/api/goals/{gid}/approve").status_code == 200
    return gid, client.get(f"/api/goals/{gid}/tree").json()


def by_title(tree: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}

    def walk(nodes: list[dict[str, Any]]) -> None:
        for n in nodes:
            out[n["title"]] = n
            walk(n["children"])

    for m in tree["modules"]:
        walk(m["topics"])
    return out


def test_sections_nest_and_only_topics_carry_weight() -> None:
    with TestClient(create_app()) as client:
        _gid, tree = imported(client)
        nodes = by_title(tree)
        oop = nodes["Learn OOP"]
        assert oop["kind"] == "section" and oop["description"] == "Classes the Python way."
        assert [c["title"] for c in oop["children"]] == [
            "Python classes",
            "Constructors",
            "Class methods",
            "Dunder methods",
        ]
        assert nodes["Dunder methods"]["kind"] == "section"
        assert nodes["Constructors"]["kind"] == "topic" and nodes["Constructors"]["children"] == []
        assert oop["est_hours"] == 3.5 and oop["topic_count"] == 4
        assert tree["hours_total"] == 5  # sections add nothing of their own


def test_a_roadmap_document_is_checked_with_readable_places() -> None:
    bad = deep(ROADMAP)
    bad["modules"][0]["sections"][0]["topics"][1]["est_hours"] = 99
    bad["modules"][0]["sections"][0]["subsections"][0]["subsections"] = [
        {"title": "Too deep", "topics": [{"title": "x", "est_hours": 1}]}
    ]
    del bad["modules"][0]["sections"][1]["topics"][0]["title"]
    with TestClient(create_app()) as client:
        report = client.post("/api/roadmaps/check", json=bad).json()
        assert not report["ok"]
        assert any(
            "module 1 'Python for backend' › section 2 'Typing' › topic 1 › title" in e for e in report["errors"]
        )
        bad["modules"][0]["sections"][1]["topics"][0]["title"] = "Type hints"
        report = client.post("/api/roadmaps/check", json=bad).json()
        assert any("two levels" in e for e in report["errors"])
        assert any("Constructors: 99 h is over" in e for e in report["errors"])
        assert client.post("/api/roadmaps/import", json=bad).status_code == 400
        good = client.post("/api/roadmaps/check", json=deep(ROADMAP)).json()
        assert good == {"ok": True, "errors": [], "gaps": [], "modules": 1, "sections": 3, "topics": 5, "hours": 5}


def test_import_makes_a_draft_and_undo_removes_it() -> None:
    with TestClient(create_app()) as client:
        res = client.post("/api/roadmaps/import", json=ROADMAP)  # thin topics: advice, not refusal
        assert res.status_code == 200, res.text
        assert res.json()["gaps"]
        gid = res.json()["id"]
        assert client.get(f"/api/goals/{gid}/tree").json()["status"] == "draft"
        assert client.get("/api/actions").json()[0]["actor"] == "you"
        undo(client)
        assert client.get(f"/api/goals/{gid}/tree").status_code == 404


def test_an_older_roadmap_with_subtopics_reads_as_sections() -> None:
    legacy = services.ModuleIn.model_validate(
        deep(
            {
                "title": "Docker",
                "topics": [
                    {"title": "Images", "est_hours": 1},
                    {"title": "Networking", "est_hours": 2, "subtopics": [{"title": "Bridge", "est_hours": 1}]},
                ],
            }
        )
    )
    assert [t.is_section for t in legacy.topics] == [False, True]


def test_a_focus_holds_every_topic_under_a_pick_and_ticking_moves_the_roadmap() -> None:
    with TestClient(create_app()) as client:
        gid, tree = imported(client)
        nodes = by_title(tree)
        res = client.post(
            "/api/focuses", json={"goal_id": gid, "picks": [{"kind": "section", "id": nodes["Learn OOP"]["id"]}]}
        )
        assert res.status_code == 200, res.text
        f = res.json()["focus"]
        assert f["title"] == "Learn OOP" and f["status"] == "active" and f["created_by"] == "you"
        assert [i["title"] for i in f["items"]] == [
            "Python classes",
            "Constructors",
            "Class methods",
            "__repr__ and __eq__",
        ]
        assert f["items"][3]["sections"] == ["Learn OOP", "Dunder methods"]
        assert f["next"]["title"] == "Python classes" and f["total"] == 4 and f["hours_total"] == 3.5
        assert all(i["target_level"] == 1 and i["round"] == 1 for i in f["items"])
        # The roadmap shows where each topic waits.
        assert by_title(client.get(f"/api/goals/{gid}/tree").json())["Constructors"]["focus"]["id"] == f["id"]

        # Ticking records mastery now: coverage moves without a log.
        first = f["items"][0]["id"]
        before = client.get(f"/api/goals/{gid}/tree").json()["coverage_pct"]
        res = client.post(f"/api/focus-items/{first}/done", json={})
        assert res.status_code == 200, res.text
        assert res.json()["done"] == 1 and res.json()["next"]["title"] == "Constructors"
        after = client.get(f"/api/goals/{gid}/tree").json()
        assert by_title(after)["Python classes"]["mastery"] == 1 and after["coverage_pct"] > before
        assert client.post(f"/api/focus-items/{first}/done", json={}).status_code == 400

        # Undo puts the roadmap back; the item is open again.
        undo(client)
        assert client.get(f"/api/goals/{gid}/tree").json()["coverage_pct"] == before
        assert client.get(f"/api/focuses/{f['id']}").json()["done"] == 0

        # The learner may pick the level; untick voids it and undo brings it back.
        client.post(f"/api/focus-items/{first}/done", json={"level": 2})
        assert by_title(client.get(f"/api/goals/{gid}/tree").json())["Python classes"]["mastery"] == 2
        client.post(f"/api/focus-items/{first}/reopen")
        assert by_title(client.get(f"/api/goals/{gid}/tree").json())["Python classes"]["mastery"] == 0
        undo(client)
        assert by_title(client.get(f"/api/goals/{gid}/tree").json())["Python classes"]["mastery"] == 2

        # Finishing every item makes the focus done.
        for item in client.get(f"/api/focuses/{f['id']}").json()["items"][1:]:
            client.post(f"/api/focus-items/{item['id']}/done", json={})
        assert client.get(f"/api/focuses/{f['id']}").json()["status"] == "done"


def test_a_second_round_aims_one_level_higher() -> None:
    with TestClient(create_app()) as client:
        gid, tree = imported(client)
        hints = by_title(tree)["Type hints"]["id"]
        first = client.post("/api/focuses", json={"goal_id": gid, "picks": [{"kind": "topic", "id": hints}]}).json()
        client.post(f"/api/focus-items/{first['focus']['items'][0]['id']}/done", json={})
        client.patch(f"/api/focuses/{first['focus']['id']}", json={"status": "closed"})
        busy = client.post(
            "/api/focuses",
            json={"goal_id": gid, "picks": [{"kind": "topic", "id": by_title(tree)["Constructors"]["id"]}]},
        ).json()
        again = client.post(
            f"/api/focuses/{busy['focus']['id']}/picks", json={"picks": [{"kind": "topic", "id": hints}]}
        )
        assert again.status_code == 200, again.text
        item = next(i for i in again.json()["focus"]["items"] if i["topic_id"] == hints)
        assert item["round"] == 2 and item["target_level"] == 2
        client.post(f"/api/focus-items/{item['id']}/done", json={})
        node = by_title(client.get(f"/api/goals/{gid}/tree").json())["Type hints"]
        assert node["mastery"] == 2 and node["rounds"] == 2


def test_a_log_that_reaches_the_target_finishes_the_item() -> None:
    with TestClient(create_app()) as client:
        gid, tree = imported(client)
        hints = by_title(tree)["Type hints"]["id"]
        f = client.post("/api/focuses", json={"goal_id": gid, "picks": [{"kind": "topic", "id": hints}]}).json()[
            "focus"
        ]
    with session_scope() as s:
        log = services.submit_log(s, gid, "Annotated a module and ran pyright.")
        services.record_log_matches(
            s,
            log["log_id"],
            [
                services.MatchIn(
                    topic_id=hints, level=1, confidence=0.9, evidence="Annotated a module", evidence_kind="code"
                )
            ],
        )
    with TestClient(create_app()) as client:
        assert client.get(f"/api/focuses/{f['id']}").json()["status"] == "done"


def test_agent_focuses_wait_for_the_learner_unless_asked() -> None:
    from learning_tracker import focus

    with TestClient(create_app()) as client:
        gid, tree = imported(client)
        nodes = by_title(tree)
    with session_scope() as s:
        new = focus.FocusNew(goal_id=gid, picks=[focus.Pick(kind="topic", id=nodes["Type hints"]["id"])])
        out = focus.create_focus(s, new, actor="agent")
        assert out["focus"]["status"] == "proposed"
        item = out["focus"]["items"][0]["id"]
        try:
            focus.complete_item(s, item, note="built it", actor="agent")
            raise AssertionError("a proposed focus cannot be ticked")
        except services.DomainError as exc:
            assert "proposed" in str(exc)
        asked = focus.FocusNew(goal_id=gid, picks=[focus.Pick(kind="module", id=tree["modules"][0]["id"])])
        out = focus.create_focus(s, asked, actor="agent", learner_asked=True)
        assert out["focus"]["status"] == "active"
        assert out["skipped"] == ["'Type hints' is already in another open focus"]
        other = out["focus"]["items"][0]["id"]
        try:
            focus.complete_item(s, other, actor="agent")
            raise AssertionError("an agent says what showed it")
        except services.DomainError as exc:
            assert "note" in str(exc)
        focus.complete_item(s, other, note="Wrote three classes", actor="agent")


async def test_an_agent_drafts_with_sections_and_works_a_focus_through_mcp() -> None:
    from mcp import Client
    from test_mcp_tools import call, call_error

    from learning_tracker.mcp_server import build_server

    doc = deep(ROADMAP)
    async with Client(build_server()) as client:
        draft = await call(client, "draft_roadmap", {"title": doc["title"], "modules": doc["modules"]})
        assert draft["gaps"] == [] and draft["topics"] == 5
        assert "[section] Learn OOP" in draft["outline"]
        gid = draft["goal_id"]
        await call(client, "activate_goal", {"goal_id": gid, "learner_approved": True})
        tree = await call(client, "get_goal_tree", {"goal_id": gid})
        oop = by_title(tree)["Learn OOP"]["id"]
        out = await call(client, "create_focus", {"goal_id": gid, "picks": [{"kind": "section", "id": oop}]})
        assert out["focus"]["status"] == "proposed"
        item = out["focus"]["items"][0]["id"]
        assert "proposed" in await call_error(client, "complete_focus_item", {"item_id": item, "note": "x"})
        await call(
            client,
            "update_focus",
            {"focus_id": out["focus"]["id"], "changes": {"status": "active"}, "learner_confirmed": True},
        )
        done = await call(client, "complete_focus_item", {"item_id": item, "note": "Wrote a Point class"})
        assert done["done"] == 1
        overview = await call(client, "get_overview")
        assert overview["focuses"][0]["next"] == "Constructors"
        # A proposal can add a whole section of topics.
        module_id = tree["modules"][0]["id"]
        section = deep({"title": "Packaging", "topics": [{"title": "pyproject.toml", "est_hours": 1}]})
        proposal = await call(
            client,
            "propose_goal_change",
            {
                "goal_id": gid,
                "title": "Add packaging",
                "reason": "You asked to ship it.",
                "kind": "new",
                "changes": [{"op": "add_section", "module_id": module_id, "section": section}],
            },
        )
        assert proposal["changes"] == ["Add section 'Packaging' to 'Python for backend' (1 h)"]
