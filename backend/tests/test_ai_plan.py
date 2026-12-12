import json
import threading
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from mcp import Client
from test_logs import active_goal
from test_mcp_tools import call
from test_plans import DETAIL

from learning_tracker import ai_plan, config, llm
from learning_tracker.app import create_app
from learning_tracker.mcp_server import build_server


def test_chat_url_and_json_parsing() -> None:
    assert llm.chat_url("http://127.0.0.1:31415") == "http://127.0.0.1:31415/v1/chat/completions"
    assert llm.chat_url("http://127.0.0.1:31415/v1/") == "http://127.0.0.1:31415/v1/chat/completions"
    assert llm.chat_url("https://openrouter.ai/api/v1") == "https://openrouter.ai/api/v1/chat/completions"
    assert llm.parse_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.parse_json('Here: {"a": {"b": 2}} done') == {"a": {"b": 2}}
    with pytest.raises(ValueError):
        llm.parse_json("no json here")


def test_chat_sends_key_and_model(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["auth"] = request.headers.get("authorization")
        seen["body"] = json.loads(request.content)
        return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": "hi"}}]})

    settings = config.Settings(llm_base_url="http://127.0.0.1:31415", llm_api_key="secret", llm_model="auto:smart")
    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert llm.chat([{"role": "user", "content": "x"}], settings=settings, client=client) == "hi"
    assert seen["url"] == "http://127.0.0.1:31415/v1/chat/completions"
    assert seen["auth"] == "Bearer secret"
    assert seen["body"]["model"] == "auto:smart" and seen["body"]["stream"] is False

    failing = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(429, json={"error": {"message": "quota exceeded"}}))
    )
    with pytest.raises(llm.LLMError, match="429: quota exceeded"):
        llm.chat([], settings=settings, client=failing)
    with pytest.raises(llm.LLMNotConfigured):
        llm.chat([], settings=config.Settings(llm_base_url=None))


def test_connect_hint_only_for_loopback_in_docker() -> None:
    url = "http://127.0.0.1:31415/v1/chat/completions"
    hint = llm.connect_hint(url, container=True)
    assert "LT_LLM_BASE_URL=http://host.docker.internal:31415/v1 " in hint
    assert llm.connect_hint(url, container=False) == ""
    assert llm.connect_hint("http://host.docker.internal:31415/v1/chat/completions", container=True) == ""


def test_skill_instructions_come_from_the_skill() -> None:
    text = ai_plan.skill_instructions()
    assert text.startswith("## Plan a day") and "Research the slice" in text
    assert "## Log a session" not in text
    assert "Research the slice" in ai_plan.system_prompt()


def plan_reply(blocks: list[dict[str, Any]]) -> str:
    return "```json\n" + json.dumps({"summary": "Images first", "blocks": blocks}) + "\n```"


async def test_plan_today_retries_with_the_servers_refusal() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        sent: list[list[llm.Message]] = []
        replies = [
            plan_reply([{"title": "Too short", "minutes": 30, "mode": "learn", "topic_id": t["Images"], **DETAIL}]),
            plan_reply(
                [
                    {"title": "Layers and caching", "minutes": 60, "mode": "learn", "topic_id": t["Images"], **DETAIL},
                    {"title": "Bridge lab", "minutes": 60, "mode": "practice", "topic_id": t["Bridge"], **DETAIL},
                ]
            ),
        ]

        def fake_chat(messages: list[llm.Message]) -> str:
            sent.append(list(messages))
            return replies[len(sent) - 1]

        result = ai_plan.plan_today(goal_id, ai_plan.PlanRequest(hours=2, focus="networking"), chat=fake_chat)
        assert [b["title"] for b in result["blocks"]] == ["Layers and caching", "Bridge lab"]
        assert result["summary"] == "Images first" and result["blocks"][0]["steps"] == DETAIL["steps"]

        system, user = sent[0][0]["content"], sent[0][1]["content"]
        assert "## Plan a day" in system and "You cannot call tools" in system
        assert '"candidates"' in user and '"focus": "networking"' in user and '"minutes_to_fill": 120' in user
        assert "add up to 30 min but the target is 120 min" in sent[1][-1]["content"]

        # Recorded like any write, so it shows on Changes and can be undone
        actions = await call(client, "get_action_log", {"limit": 1})
        assert actions[0]["tool"] == "plan_with_ai"
        await call(client, "undo_last_action", {"confirm": True})
        assert await call(client, "get_plan", {"goal_id": goal_id}) is None

        # Today has a plan now? Asking again without replace is refused before calling the model
        ai_plan.plan_today(goal_id, ai_plan.PlanRequest(hours=2), chat=lambda m: replies[1])
        with pytest.raises(ai_plan.PlanExists):
            ai_plan.plan_today(goal_id, ai_plan.PlanRequest(hours=2), chat=lambda m: pytest.fail("no call"))


async def test_plan_today_gives_up_after_three_refusals() -> None:
    async with Client(build_server()) as client:
        goal_id, _ = await active_goal(client)
        with pytest.raises(llm.LLMError, match="refused 3 times"):
            ai_plan.plan_today(goal_id, ai_plan.PlanRequest(hours=2), chat=lambda m: "I can't do JSON")


@pytest.fixture(autouse=True)
def no_jobs_between_tests() -> None:
    ai_plan._jobs.clear()  # pyright: ignore[reportPrivateUsage]


def wait_for_job(goal_id: int) -> dict[str, Any]:
    job = ai_plan._jobs[ai_plan._key(goal_id)]  # pyright: ignore[reportPrivateUsage]
    assert job.thread is not None
    job.thread.join(timeout=10)
    status = ai_plan.job_status(goal_id)
    assert status is not None
    return status


async def test_api_plan_with_ai_runs_in_the_background(monkeypatch: pytest.MonkeyPatch) -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
    with TestClient(create_app()) as http:
        assert http.get("/api/llm").json() == {"configured": False, "model": None}
        res = http.post(f"/api/goals/{goal_id}/plan/ai", json={"hours": 2})
        assert res.status_code == 503 and "LT_LLM_BASE_URL" in res.json()["detail"]
        assert http.get(f"/api/goals/{goal_id}/plan/ai").json() is None

        # The request returns at once with a running job; a second one waits its turn
        gate = threading.Event()
        reply = plan_reply([{"title": "Images", "minutes": 120, "mode": "learn", "topic_id": t["Images"], **DETAIL}])

        def slow_chat(messages: list[llm.Message]) -> str:
            gate.wait(timeout=10)
            return reply

        monkeypatch.setenv("LT_LLM_BASE_URL", "http://127.0.0.1:31415/v1")
        config.get_settings.cache_clear()
        monkeypatch.setattr(llm, "chat", slow_chat)
        res = http.post(f"/api/goals/{goal_id}/plan/ai", json={"hours": 2, "mode": "learn"})
        assert res.status_code == 202 and res.json()["status"] == "running"
        assert http.get(f"/api/goals/{goal_id}/plan/ai").json()["status"] == "running"
        busy = http.post(f"/api/goals/{goal_id}/plan/ai", json={"hours": 2, "replace": True})
        assert busy.status_code == 409 and "already being made" in busy.json()["detail"]
        assert http.get(f"/api/goals/{goal_id}/plan").json() is None  # the app keeps answering meanwhile
        gate.set()
        assert wait_for_job(goal_id)["status"] == "done"
        assert http.get(f"/api/goals/{goal_id}/plan").json()["blocks"][0]["title"] == "Images"

        # Today has a plan: refused up front unless replacing
        assert http.post(f"/api/goals/{goal_id}/plan/ai", json={"hours": 2}).status_code == 409

        # A failure is kept on the job for the dashboard to show
        monkeypatch.setattr(llm, "chat", lambda messages: "not json")
        assert http.post(f"/api/goals/{goal_id}/plan/ai", json={"hours": 2, "replace": True}).status_code == 202
        failed = wait_for_job(goal_id)
        assert failed["status"] == "failed" and "refused 3 times" in failed["error"]
        assert http.get(f"/api/goals/{goal_id}/plan").json()["blocks"][0]["title"] == "Images"  # old plan kept
