"""Quizzes: rules for agents and the learner, scoring, effects of a result, undo, AI, by hand."""

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient
from mcp import Client
from test_item_checks import leaf
from test_logs import active_goal, match
from test_mcp_tools import call, call_error
from test_revision import TODAY, ago, in_days, row

from learning_tracker import config, llm, quiz
from learning_tracker.app import create_app
from learning_tracker.mcp_server import build_server


def questions(n: int = 3) -> list[dict[str, Any]]:
    """Three questions on Images (concepts from test_mcp_tools.deep)."""
    qs = [
        {
            "kind": "choice",
            "prompt": "What does a layer cache?",
            "choices": ["A build step's result", "A running container"],
            "answer": "A build step's result",
            "explanation": "Each instruction makes a layer.",
            "concept": "Images basics",
        },
        {
            "kind": "short",
            "prompt": "Name a pitfall of large images.",
            "answer": "Slow pulls and a bigger attack surface.",
            "concept": "common pitfalls",  # matched without case
        },
        {
            "kind": "choice",
            "prompt": "Use an image to...",
            "choices": ["ship an app with its dependencies", "store a database's data"],
            "answer": "ship an app with its dependencies",
            "outcome": "Explain and use Images",
        },
    ]
    return qs[:n]


def answers(right: int, short_grade: str = "right") -> list[dict[str, Any]]:
    """Answers with the first `right` choice questions right; the short one graded as given."""
    q1 = "A build step's result" if right >= 1 else "A running container"
    q3 = "ship an app with its dependencies" if right >= 2 else "store a database's data"
    return [
        {"question_id": "q1", "answer": q1},
        {"question_id": "q2", "answer": "Slow pulls", "grade": short_grade},
        {"question_id": "q3", "answer": q3},
    ]


async def test_agent_rules_and_reading() -> None:
    async with Client(build_server()) as client:
        _goal_id, t = await active_goal(client)
        msg = await call_error(client, "create_quiz", {"topic_id": t["Images"], "questions": questions(2)})
        assert "2 question(s)" in msg
        bad = questions()
        bad[0] = bad[0] | {"answer": "Something else"}
        bad[1] = bad[1] | {"concept": "", "outcome": ""}
        bad[2] = bad[2] | {"outcome": "Fly a plane"}
        msg = await call_error(client, "create_quiz", {"topic_id": t["Images"], "questions": bad})
        assert "not one of its choices" in msg and "checks none" in msg and "no outcome 'Fly a plane'" in msg

        made = await call(client, "create_quiz", {"topic_id": t["Images"], "questions": questions()})
        assert made["title"] == "Quiz: Images" and [q["id"] for q in made["questions"]] == ["q1", "q2", "q3"]
        assert made["questions"][1]["concept"] == "Common pitfalls"  # stored as the topic words it
        listed = await call(client, "list_quizzes", {"topic_id": t["Images"]})
        assert listed[0]["questions"] == 3 and listed[0]["attempts"] == 0
        got = await call(client, "get_quiz", {"quiz_id": made["id"]})
        assert got["questions"][0]["answer"] == "A build step's result"


async def test_attempt_effects_and_undo() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        await call(
            client,
            "submit_log",
            {"goal_id": goal_id, "raw_text": "studied", "day": ago(5), "matches": [match(t["Images"], 1)]},
        )
        made = await call(client, "create_quiz", {"topic_id": t["Images"], "questions": questions()})
        args = {"quiz_id": made["id"], "answers": answers(2), "learner_confirmed": False}
        assert "Ask the learner" in await call_error(client, "record_quiz_attempt", args)

        # Short answers need the learner's grade.
        no_grade = [a | {"grade": None} for a in answers(2)]
        msg = await call_error(client, "record_quiz_attempt", args | {"answers": no_grade, "learner_confirmed": True})
        assert "Grade the short answer" in msg

        # 2.5 of 3 = 83%: a good revision and every item of a right answer marked.
        out = await call(
            client, "record_quiz_attempt", args | {"answers": answers(2, "partly"), "learner_confirmed": True}
        )
        assert out["score_pct"] == 83 and out["results"][1]["grade"] == "partly"
        assert {(m["kind"], m["item"]) for m in out["marked"]} == {
            ("concept", "Images basics"),
            ("outcome", "Explain and use Images"),
        }
        assert out["can_count_as_practice"] and out["level"] == 1
        images = row(await call(client, "get_revision_queue", {}), t["Images"])
        assert images["last_revised"] == TODAY.isoformat() and images["due"] == in_days(3) and images["has_quiz"]

        # Undo voids the attempt, the revision and the marks together.
        await call(client, "undo_last_action", {"confirm": True})
        images = row(await call(client, "get_revision_queue", {}), t["Images"])
        assert images["last_revised"] is None
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id, "detail": True})
        node = leaf(tree, t["Images"])
        assert node["concepts_done"] == [] and node["outcomes_done"] == []
        assert (await call(client, "list_quizzes", {}))[0]["attempts"] == 0

        # Below 50%: a "forgot" revision and no marks.
        out = await call(
            client, "record_quiz_attempt", args | {"answers": answers(0, "wrong"), "learner_confirmed": True}
        )
        assert out["score_pct"] == 0 and out["marked"] == [] and out["effects"] == ["revision (forgot)"]


async def test_count_as_practice_raises_introduced_to_practiced_only() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        made = await call(client, "create_quiz", {"topic_id": t["Images"], "questions": questions()})
        args = {"quiz_id": made["id"], "answers": answers(2), "learner_confirmed": True, "count_as_practice": True}
        assert "only for an Introduced topic" in await call_error(client, "record_quiz_attempt", args)
        await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "read", "matches": [match(t["Images"], 1)]})
        low = args | {"answers": answers(1, "wrong")}
        assert "from 80%" in await call_error(client, "record_quiz_attempt", low)

        out = await call(client, "record_quiz_attempt", args)
        assert out["level"] == 2 and "raised to practiced" in out["effects"]
        assert not any(e.startswith("revision") for e in out["effects"])  # a new ladder starts instead
        logs = await call(client, "list_logs", {"goal_id": goal_id})
        assert logs[0]["raw_text"].startswith("Quiz on Images: 3/3 (100%)")

        # Undo takes the level, the log and the attempt back.
        await call(client, "undo_last_action", {"confirm": True})
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert leaf(tree, t["Images"])["mastery"] == 1
        logs = await call(client, "list_logs", {"goal_id": goal_id})
        assert not any(x["raw_text"].startswith("Quiz on") for x in logs)


async def test_weekly_review_counts_quizzes() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        await call(client, "submit_log", {"goal_id": goal_id, "raw_text": "read", "matches": [match(t["Images"], 1)]})
        made = await call(client, "create_quiz", {"topic_id": t["Images"], "questions": questions()})
        args = {"quiz_id": made["id"], "learner_confirmed": True}
        await call(client, "record_quiz_attempt", args | {"answers": answers(2)})
        await call(client, "record_quiz_attempt", args | {"answers": answers(0, "wrong")})
        review = await call(client, "get_weekly_review", {"goal_id": goal_id})
        assert review["figures"]["quizzes"] == 2 and review["figures"]["quiz_avg_pct"] == 50


async def test_learner_by_hand_and_ai(monkeypatch: pytest.MonkeyPatch) -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
    with TestClient(create_app()) as http:
        # The learner may write a one-question quiz tied to nothing: warnings, not refusals.
        one = [{"kind": "short", "prompt": "What is an image?", "answer": "A template for containers."}]
        res = http.post(f"/api/topics/{t['Images']}/quizzes", json={"title": "Mine", "questions": one})
        assert res.status_code == 200, res.text
        mine = res.json()
        assert len(mine["warnings"]) == 2
        # Hard rules still hold.
        bad = [{"kind": "choice", "prompt": "?", "choices": ["a", "a"], "answer": "a"}]
        assert "same choice twice" in http.post(f"/api/topics/{t['Images']}/quizzes", json={"questions": bad}).text

        # Taking it hides the key; edit and remove are recorded and undone.
        hidden = http.get(f"/api/quizzes/{mine['id']}").json()
        assert "answer" not in hidden["questions"][0]
        assert http.get(f"/api/quizzes/{mine['id']}?with_key=true").json()["questions"][0]["answer"]
        edit = http.put(f"/api/quizzes/{mine['id']}", json={"title": "Renamed", "questions": one})
        assert edit.json()["title"] == "Renamed"
        undo = http.get("/api/actions/undo").json()
        http.post("/api/actions/undo", json={"action_id": undo["action"]["id"]})
        assert http.get(f"/api/quizzes/{mine['id']}").json()["title"] == "Mine"
        assert http.delete(f"/api/quizzes/{mine['id']}").status_code == 200
        assert http.get(f"/api/quizzes/{mine['id']}").status_code == 404

        # A not-started topic: the attempt is stored, with no revision.
        made = http.post(f"/api/topics/{t['Images']}/quizzes", json={"questions": questions()}).json()
        res = http.post(f"/api/quizzes/{made['id']}/attempts", json={"answers": answers(2)})
        assert res.status_code == 200 and res.json()["effects"] == ["3 item(s) marked"]
        assert http.get("/api/actions").json()[0]["actor"] == "you"

        # Generate with AI: 503 until a model API is set, then refusals go back to the model.
        assert http.post(f"/api/topics/{t['Pods']}/quizzes/ai").status_code == 503
        monkeypatch.setenv("LT_LLM_BASE_URL", "http://127.0.0.1:31415/v1")
        config.get_settings.cache_clear()
        assert "no notes yet" in http.post(f"/api/topics/{t['Pods']}/quizzes/ai").text
        http.put(f"/api/notes/{t['Images']}", json={"markdown": "# Images\n\nLayers are cached."})
        sent: list[list[llm.Message]] = []
        replies = [json.dumps({"questions": questions(2)}), json.dumps({"title": "AI", "questions": questions()})]

        def fake_chat(messages: list[llm.Message]) -> str:
            sent.append(list(messages))
            return replies[len(sent) - 1]

        monkeypatch.setattr(llm, "chat", fake_chat)
        res = http.post(f"/api/topics/{t['Images']}/quizzes/ai")
        assert res.status_code == 200, res.text
        assert res.json()["title"] == "AI" and len(sent) == 2
        assert "Layers are cached." in sent[0][1]["content"] and "## Write a quiz" in sent[0][0]["content"]
        assert "2 question(s)" in sent[1][-1]["content"]
        assert http.get("/api/actions").json()[0]["actor"] == "ai"
    assert quiz.MAX_QUESTIONS == 10 and goal_id
