from typing import Any

from fastapi.testclient import TestClient
from mcp import Client
from test_logs import active_goal, match
from test_mcp_tools import call, call_error, deep

from learning_tracker.app import create_app
from learning_tracker.mcp_server import build_server


def propose(goal_id: int, title: str, changes: list[dict[str, Any]], kind: str = "new", **extra: Any) -> dict[str, Any]:
    return {
        "goal_id": goal_id,
        "title": title,
        "reason": "You mentioned it in your logs.",
        "kind": kind,
        "changes": changes,
        **extra,
    }


async def module_ids(client: Client, goal_id: int) -> list[int]:
    tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
    return [m["id"] for m in tree["modules"]]


async def test_propose_shows_impact_and_approval_applies_a_new_version() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)  # leaves: Images 4, Bridge 2, Ports 2, Pods 8 = 16h
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "built an image"})
        await call(
            client,
            "record_log_matches",
            {
                "log_id": log["log_id"],
                "matches": [match(t["Images"], 3, "project", outcomes=["Explain and use Images"])],
            },
        )
        containers, orchestration = await module_ids(client, goal_id)

        p = await call(
            client,
            "propose_goal_change",
            propose(
                goal_id,
                "Add Helm",
                [
                    {"op": "add_topic", "module_id": orchestration, "topic": deep({"title": "Helm", "est_hours": 4})},
                    {"op": "edit_topic", "topic_id": t["Pods"], "est_hours": 4},
                ],
                source=f"log {log['log_id']}",
            ),
        )
        assert p["status"] == "proposed"
        assert p["changes"] == ["Add topic 'Helm' to 'Orchestration' (4 h)", "Edit 'Pods': estimate 8 h → 4 h"]
        assert (p["coverage_before"], p["coverage_after"]) == (25.0, 25.0)  # 4 of 16h, then 4 of 16h
        assert (p["hours_total_before"], p["hours_total_after"]) == (16, 16)

        # Nothing changed yet
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert tree["version"] == 1 and len(tree["modules"][1]["topics"]) == 1
        snap = await call(client, "get_progress_snapshot", {"goal_id": goal_id})
        assert snap["open_proposals"] == 1

        # The learner must have decided
        assert "decision" in await call_error(
            client, "resolve_proposal", {"proposal_id": p["id"], "approve": True, "learner_confirmed": False}
        )
        done = await call(
            client, "resolve_proposal", {"proposal_id": p["id"], "approve": True, "learner_confirmed": True}
        )
        assert done["status"] == "approved" and done["goal_version"] == 2

        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert tree["version"] == 2
        assert [x["title"] for x in tree["modules"][1]["topics"]] == ["Pods", "Helm"]
        assert tree["hours_total"] == 16
        history = await call(client, "get_goal_history", {"goal_id": goal_id})
        assert history[0]["version"] == 2 and history[0]["reason"] == "Approved: Add Helm"
        assert "Add topic 'Helm'" in history[0]["changes"][0]
        assert "already approved" in await call_error(
            client, "resolve_proposal", {"proposal_id": p["id"], "approve": False, "learner_confirmed": True}
        )


async def test_subtopics_modules_and_removal() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        containers, orchestration = await module_ids(client, goal_id)
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        networking = tree["modules"][0]["topics"][1]["id"]

        p = await call(
            client,
            "propose_goal_change",
            propose(
                goal_id,
                "Restructure",
                [
                    {
                        "op": "add_topic",
                        "module_id": containers,
                        "parent_topic_id": networking,
                        "topic": deep({"title": "Overlay", "est_hours": 3}),
                    },
                    {
                        "op": "add_topic",
                        "module_id": containers,
                        "after_topic_id": t["Images"],
                        "topic": deep({"title": "Dockerfile", "est_hours": 2}),
                    },
                    {
                        "op": "add_module",
                        "title": "Security",
                        "milestone": "A hardened image passes a scan",
                        "after_module_id": containers,
                        "topics": deep([{"title": "Rootless", "est_hours": 2}, {"title": "Scanning", "est_hours": 1}]),
                    },
                    {"op": "remove_topic", "topic_id": t["Pods"]},
                ],
                kind="adjust",
            ),
        )
        assert p["changes"][2] == "Add module 'Security' with 2 topics (3 h)"
        assert p["changes"][3] == "Remove 'Pods' (8 h; history is kept)"
        assert p["hours_total_after"] == 16 + 3 + 2 + 3 - 8

        await call(client, "resolve_proposal", {"proposal_id": p["id"], "approve": True, "learner_confirmed": True})
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert [m["title"] for m in tree["modules"]] == ["Containers", "Security", "Orchestration"]
        assert [x["title"] for x in tree["modules"][0]["topics"]] == ["Images", "Dockerfile", "Networking"]
        assert [x["title"] for x in tree["modules"][0]["topics"][2]["children"]] == ["Bridge", "Ports", "Overlay"]
        assert tree["modules"][2]["topics"] == []  # Pods removed
        assert tree["hours_total"] == 16

        # Removed topics are not matchable any more
        log = await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "pods"})
        assert "Orchestration › Pods" not in {x["path"] for x in log["topics"]}


async def test_rules_open_limit_rejections_and_bad_changes() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        _, orchestration = await module_ids(client, goal_id)

        def add(title: str) -> list[dict[str, Any]]:
            return [{"op": "add_topic", "module_id": orchestration, "topic": deep({"title": title, "est_hours": 1})}]

        bad = await call_error(
            client,
            "propose_goal_change",
            propose(
                goal_id,
                "Bad",
                [
                    {"op": "edit_topic", "topic_id": 9999, "est_hours": 2},
                    {"op": "add_topic", "module_id": 9999, "topic": deep({"title": "X", "est_hours": 1})},
                ],
            ),
        )
        assert "topic 9999 is not a current topic" in bad and "module 9999 is not part" in bad

        first = await call(client, "propose_goal_change", propose(goal_id, "Add Helm", add("Helm")))
        assert "already waiting" in await call_error(
            client, "propose_goal_change", propose(goal_id, "add  helm", add("x"))
        )
        await call(client, "propose_goal_change", propose(goal_id, "Add Kustomize", add("Kustomize")))
        await call(client, "propose_goal_change", propose(goal_id, "Add Istio", add("Istio")))
        assert "3 proposals are already waiting" in await call_error(
            client, "propose_goal_change", propose(goal_id, "Add Argo", add("Argo"))
        )

        await call(
            client,
            "resolve_proposal",
            {"proposal_id": first["id"], "approve": False, "learner_confirmed": True, "note": "not now"},
        )
        msg = await call_error(client, "propose_goal_change", propose(goal_id, "Add Helm", add("Helm")))
        assert "rejected 'Add Helm' before ('not now')" in msg
        again = await call(
            client, "propose_goal_change", propose(goal_id, "Add Helm", add("Helm"), learner_requested=True)
        )
        assert again["source"] == "learner asked"


async def test_cannot_remove_everything_and_drafts_use_structure() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        tops = [x["id"] for m in tree["modules"] for x in m["topics"]]
        msg = await call_error(
            client,
            "propose_goal_change",
            propose(goal_id, "Wipe", [{"op": "remove_topic", "topic_id": i} for i in tops], kind="adjust"),
        )
        assert "no topics left" in msg

        draft = await call(client, "create_goal", {"title": "Draft"})
        assert "set_goal_structure" in await call_error(
            client, "propose_goal_change", propose(draft["id"], "X", [{"op": "remove_topic", "topic_id": tops[0]}])
        )


async def test_stale_proposal_is_refused_on_approval() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        a = await call(
            client,
            "propose_goal_change",
            propose(goal_id, "Drop pods", [{"op": "remove_topic", "topic_id": t["Pods"]}], kind="adjust"),
        )
        b = await call(
            client,
            "propose_goal_change",
            propose(
                goal_id, "Pods estimate", [{"op": "edit_topic", "topic_id": t["Pods"], "est_hours": 3}], kind="adjust"
            ),
        )
        await call(client, "resolve_proposal", {"proposal_id": a["id"], "approve": True, "learner_confirmed": True})
        msg = await call_error(
            client, "resolve_proposal", {"proposal_id": b["id"], "approve": True, "learner_confirmed": True}
        )
        assert "no longer fits the roadmap" in msg


async def test_dashboard_approves_and_rejects() -> None:
    async with Client(build_server()) as client:
        goal_id, _ = await active_goal(client)
        _, orchestration = await module_ids(client, goal_id)
        p = await call(
            client,
            "propose_goal_change",
            propose(
                goal_id,
                "Add Helm",
                [{"op": "add_topic", "module_id": orchestration, "topic": deep({"title": "Helm", "est_hours": 4})}],
            ),
        )

    api = TestClient(create_app())
    waiting = api.get(f"/api/proposals?goal_id={goal_id}&status=proposed").json()
    assert [x["title"] for x in waiting] == ["Add Helm"]
    res = api.post(f"/api/proposals/{p['id']}/resolve", json={"approve": True})
    assert res.status_code == 200 and res.json()["goal_version"] == 2
    assert api.post(f"/api/proposals/{p['id']}/resolve", json={"approve": False}).status_code == 409
    assert api.post("/api/proposals/999/resolve", json={"approve": True}).status_code == 404
    assert api.get(f"/api/goals/{goal_id}/history").json()[0]["version"] == 2
    assert api.get("/api/actions").json()[0]["summary"] == "You approved 'Add Helm' (v2)"
