import pytest
from fastapi.testclient import TestClient
from test_mcp_tools import deep

from learning_tracker import config, services
from learning_tracker.app import create_app
from learning_tracker.db import session_scope


def test_health_and_empty_goals() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/api/goals").json() == []
        assert client.get("/api/goals/99/tree").status_code == 404


def test_goal_visible_to_dashboard() -> None:
    with session_scope() as s:
        goal = services.create_goal(s, "Learn Rust")
        services.set_goal_structure(
            s,
            goal.id or 0,
            [
                services.ModuleIn.model_validate(
                    deep({"title": "Basics", "topics": [{"title": "Ownership", "est_hours": 5}]})
                )
            ],
        )
    with TestClient(create_app()) as client:
        goals = client.get("/api/goals").json()
        assert goals[0]["title"] == "Learn Rust"
        assert goals[0]["hours_total"] == 5


def test_token_required_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LT_API_TOKEN", "s3cret")
    config.get_settings.cache_clear()
    with TestClient(create_app()) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/goals").status_code == 401
        assert client.post("/mcp/", json={}).status_code == 401
        assert client.get("/api/goals", headers={"Authorization": "Bearer s3cret"}).status_code == 200


def test_mcp_endpoint_mounted() -> None:
    with TestClient(create_app()) as client:
        resp = client.post(
            "/mcp/",
            headers={"Accept": "application/json, text/event-stream", "Content-Type": "application/json"},
            json={"jsonrpc": "2.0", "id": 1, "method": "ping"},
        )
        assert resp.status_code != 404


def test_logs_and_coverage_endpoints() -> None:
    with session_scope() as s:
        goal = services.create_goal(s, "API goal")
        services.set_goal_structure(
            s,
            goal.id or 0,
            [services.ModuleIn.model_validate(deep({"title": "M", "topics": [{"title": "T", "est_hours": 2}]}))],
        )
        services.activate_goal(s, goal.id or 0)
        goal_id = goal.id or 0
        log = services.submit_log(s, goal_id, "did T", hours=1)
        topic_id = log["topics"][0]["topic_id"]
        services.record_log_matches(
            s,
            log["log_id"],
            [services.MatchIn(topic_id=topic_id, level=1, confidence=1, evidence="did T", evidence_kind="read")],
        )

    client = TestClient(create_app())
    logs = client.get(f"/api/goals/{goal_id}/logs").json()
    assert logs[0]["matches"][0]["topic"] == "M › T"
    assert client.get(f"/api/goals/{goal_id}/coverage").json()[0]["coverage_pct"] == 30.0
    assert client.get(f"/api/goals/{goal_id}/snapshot").json()["today"]["coverage_delta_pct"] == 30.0
    assert client.get("/api/goals/999/logs").status_code == 404
