"""Progress inside a topic: concepts covered and outcomes met, from logs and by hand."""

from typing import Any

from fastapi.testclient import TestClient
from mcp import Client
from test_human_edits import active_goal as http_goal
from test_human_edits import tree as http_tree
from test_human_edits import undo as http_undo
from test_logs import active_goal, match
from test_mcp_tools import call, call_error

from learning_tracker.app import create_app
from learning_tracker.mcp_server import build_server

# The fixture roadmap gives every topic these concepts and one outcome.
CONCEPTS = ["{} basics", "Common pitfalls", "When to use it"]


def leaf(tree: dict[str, Any], topic_id: int) -> dict[str, Any]:
    def walk(nodes: list[dict[str, Any]]) -> dict[str, Any] | None:
        for n in nodes:
            if n["id"] == topic_id:
                return n
            found = walk(n["children"])
            if found:
                return found
        return None

    for m in tree["modules"]:
        found = walk(m["topics"])
        if found:
            return found
    raise AssertionError(topic_id)


async def test_a_log_marks_only_the_concepts_it_shows() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "Read the basics of images"})
        images = next(x for x in log["topics"] if x["topic_id"] == t["Images"])
        assert images["open_concepts"] == [c.format("Images") for c in CONCEPTS]
        assert images["open_outcomes"] == ["Explain and use Images"]

        result = await call(
            client,
            "record_log_matches",
            {"log_id": log["log_id"], "matches": [match(t["Images"], 1, concepts=["images BASICS"])]},
        )
        assert result["marked"][0]["concepts"] == ["Images basics"]
        assert result["still_open"][0]["concepts"] == ["Common pitfalls", "When to use it"]
        assert result["still_open"][0]["outcomes"] == ["Explain and use Images"]

        tree = await call(client, "get_goal_tree", {"goal_id": goal_id, "detail": True})
        node = leaf(tree, t["Images"])
        assert node["concepts_done"] == ["Images basics"] and node["outcomes_done"] == []
        assert node["items"] == {"concepts": 3, "concepts_done": 1, "outcomes": 1, "outcomes_done": 0}

        # A later log at the same level still marks new items.
        again = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "Hit the common pitfalls"})
        result = await call(
            client,
            "record_log_matches",
            {"log_id": again["log_id"], "matches": [match(t["Images"], 1, concepts=["Common pitfalls"])]},
        )
        assert result["applied"] == [] and result["marked"][0]["concepts"] == ["Common pitfalls"]

        # Undo voids the marks with the match.
        await call(client, "undo_last_action", {"confirm": True})
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert leaf(tree, t["Images"])["items"]["concepts_done"] == 1


async def test_unknown_items_and_applied_with_open_outcomes_are_refused() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "built an image"})
        msg = await call_error(
            client,
            "record_log_matches",
            {"log_id": log["log_id"], "matches": [match(t["Images"], 1, concepts=["Kubernetes"])]},
        )
        assert "has no concept 'Kubernetes'" in msg and "Images basics" in msg
        msg = await call_error(
            client, "record_log_matches", {"log_id": log["log_id"], "matches": [match(t["Images"], 3, "project")]}
        )
        assert "can reach applied only when every outcome is met" in msg
        assert "Explain and use Images" in msg


async def test_past_logs_can_be_rechecked_with_quoted_evidence() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "Read when to use images today"})
        await call(client, "record_log_matches", {"log_id": log["log_id"], "matches": [match(t["Images"], 1)]})

        msg = await call_error(
            client,
            "mark_topic_items",
            {"log_id": log["log_id"], "topic_id": t["Images"], "concepts": ["When to use it"], "evidence": "made up"},
        )
        assert "must be words from log" in msg
        result = await call(
            client,
            "mark_topic_items",
            {
                "log_id": log["log_id"],
                "topic_id": t["Images"],
                "concepts": ["When to use it"],
                "evidence": "when to use images",
            },
        )
        assert result["marked"] == [{"kind": "concept", "item": "When to use it"}]
        assert result["open_concepts"] == ["Images basics", "Common pitfalls"]
        await call(client, "undo_last_action", {"confirm": True})
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert leaf(tree, t["Images"])["items"]["concepts_done"] == 0


def test_the_learner_ticks_and_unticks_items_by_hand() -> None:
    gid, topics = http_goal()
    with TestClient(create_app()) as client:
        url = f"/api/topics/{topics['Images']}/items"
        res = client.post(url, json={"kind": "outcome", "item": "Explain and use Images", "done": True})
        assert res.status_code == 200, res.text
        assert res.json()["outcomes_done"] == ["Explain and use Images"]
        assert (
            client.post(url, json={"kind": "outcome", "item": "Explain and use Images", "done": True}).status_code
            == 400
        )
        assert client.post(url, json={"kind": "concept", "item": "Nope", "done": True}).status_code == 400
        actions = client.get("/api/actions").json()
        assert actions[0]["actor"] == "you" and actions[0]["summary"].startswith("You ticked")

        node = leaf(http_tree(client, gid), topics["Images"])
        assert node["outcomes_done"] == ["Explain and use Images"]
        http_undo(client)
        assert leaf(http_tree(client, gid), topics["Images"])["outcomes_done"] == []

        client.post(url, json={"kind": "concept", "item": "Common pitfalls", "done": True})
        client.post(url, json={"kind": "concept", "item": "Common pitfalls", "done": False})
        assert leaf(http_tree(client, gid), topics["Images"])["concepts_done"] == []


def test_the_learner_may_set_applied_with_open_outcomes_but_is_warned() -> None:
    gid, topics = http_goal()
    with TestClient(create_app()) as client:
        res = client.post(
            f"/api/goals/{gid}/logs", json={"levels": [{"topic_id": topics["Images"], "level": 3}], "raw_text": "x"}
        )
        assert res.status_code == 200, res.text
        assert "outcome(s) are not ticked yet" in res.json()["warnings"][0]
