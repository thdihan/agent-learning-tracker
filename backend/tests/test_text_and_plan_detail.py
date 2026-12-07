from mcp import Client
from test_logs import active_goal
from test_mcp_tools import ROADMAP, call, call_error, deep

from learning_tracker.db import session_scope
from learning_tracker.mcp_server import build_server
from learning_tracker.models import Module
from learning_tracker.services import clean_text

ESCAPED = "Phase 1 · Month 1 | 36 hours\\n\\nThis module pairs **IBM Course 1** with a book.\\n\\n**How to study:** read first."


def test_clean_text_unescapes_only_when_text_is_double_escaped() -> None:
    assert clean_text(ESCAPED).split("\n")[0] == "Phase 1 · Month 1 | 36 hours"
    assert "\n\n**How to study:**" in clean_text(ESCAPED)
    assert clean_text('Use `print("a\\nb")`\\nthen run it') == 'Use `print("a\\nb")`\nthen run it'
    assert clean_text("real\nbreaks keep a literal \\n") == "real\nbreaks keep a literal \\n"
    assert clean_text("  plain  ") == "plain"


async def test_roadmap_text_is_stored_and_read_with_real_newlines() -> None:
    modules = deep(ROADMAP)
    modules[0]["guide_md"] = ESCAPED
    modules[0]["topics"][0]["approach"] = "1. Read ch. 3\\n2. Build an image"
    async with Client(build_server()) as client:
        goal = await call(client, "draft_roadmap", {"title": "Docker", "modules": modules})
        tree = await call(client, "get_goal_tree", {"goal_id": goal["goal_id"], "detail": True})
        assert tree["modules"][0]["guide_md"].startswith("Phase 1 · Month 1 | 36 hours\n\nThis module")
        assert tree["modules"][0]["topics"][0]["approach"] == "1. Read ch. 3\n2. Build an image"
        with session_scope() as s:  # rows saved before the fix are cleaned when read
            module = s.get(Module, tree["modules"][0]["id"])
            assert module is not None
            module.guide_md = ESCAPED
            s.add(module)
        tree = await call(client, "get_goal_tree", {"goal_id": goal["goal_id"], "detail": True})
        assert "\\n" not in tree["modules"][0]["guide_md"]


async def test_plan_blocks_need_steps_and_sources() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        candidates = await call(client, "get_plan_candidates", {"goal_id": goal_id})
        assert candidates["candidates"][0]["concepts"] and candidates["candidates"][0]["approach"]

        thin = {"title": "Study images", "minutes": 60, "topic_id": t["Images"], "mode": "learn"}
        error = await call_error(client, "create_daily_plan", {"goal_id": goal_id, "hours": 1, "blocks": [thin]})
        assert "concrete steps" in error and "what to study from" in error

        bad_link = thin | {"steps": ["a", "b"], "sources": [{"title": "x", "url": "javascript:alert(1)"}]}
        assert "http" in await call_error(
            client, "create_daily_plan", {"goal_id": goal_id, "hours": 1, "blocks": [bad_link]}
        )

        detailed = thin | {
            "steps": ["Read how layers are cached\\nand why order matters", "Rebuild an image after moving COPY"],
            "sources": [
                {"title": "Docker docs: Build cache", "url": "https://docs.docker.com/build/cache/"},
                {"title": "Docker Deep Dive", "note": "ch. 8, pages 120-131"},
            ],
        }
        plan = await call(client, "create_daily_plan", {"goal_id": goal_id, "hours": 1, "blocks": [detailed]})
        block = plan["blocks"][0]
        assert block["steps"][0] == "Read how layers are cached\nand why order matters"
        assert block["sources"][0]["url"] == "https://docs.docker.com/build/cache/"
        assert block["sources"][1] == {"title": "Docker Deep Dive", "note": "ch. 8, pages 120-131"}

        # a short practice block needs neither
        quick = {"title": "Quiz yourself", "minutes": 10, "mode": "practice"}
        more = detailed | {"minutes": 50}
        await call(
            client,
            "create_daily_plan",
            {"goal_id": goal_id, "hours": 1, "replace": True, "blocks": [more, quick]},
        )


async def test_a_proposal_can_suggest_sources_for_a_topic() -> None:
    async with Client(build_server()) as client:
        goal_id, t = await active_goal(client)
        book = await call(
            client, "add_text_resource", {"title": "Kubernetes book", "text": "# Pods\n\nx\n\n# Svc\n\ny"}
        )
        edit = {"op": "edit_topic", "topic_id": t["Pods"], "sources": [{"resource_id": book["id"], "section": 0}]}
        args = {"goal_id": goal_id, "title": "Better source for Pods", "reason": "clearer", "kind": "adjust"}
        missing = {"op": "edit_topic", "topic_id": t["Pods"], "sources": [{"resource_id": 999}]}
        assert "ingest it first" in await call_error(client, "propose_goal_change", args | {"changes": [missing]})
        proposal = await call(client, "propose_goal_change", args | {"changes": [edit]})
        assert "sources: Kubernetes book" in proposal["changes"][0]
        await call(
            client, "resolve_proposal", {"proposal_id": proposal["id"], "approve": True, "learner_confirmed": True}
        )
        tree = await call(client, "get_goal_tree", {"goal_id": goal_id})
        assert tree["modules"][1]["topics"][0]["sources"][0]["title"] == "Kubernetes book"
