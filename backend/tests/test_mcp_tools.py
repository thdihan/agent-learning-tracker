from typing import Any

from mcp import Client

from learning_tracker.db import session_scope
from learning_tracker.mcp_server import build_server
from learning_tracker.models import Mastery, MasteryEvent


def deep(obj: Any) -> Any:
    """Fill the detail a roadmap needs before approval (description, concepts, outcomes, approach,
    milestones), so fixtures can stay short. Values already given are kept."""
    if isinstance(obj, list):
        return [deep(x) for x in obj]
    if not isinstance(obj, dict):
        return obj
    out = {k: deep(v) for k, v in obj.items()}
    if "topics" in out:
        out.setdefault("milestone", f"Show {out.get('title', 'it')} working end to end")
    if "est_hours" in out and "title" in out and "op" not in out:
        out.setdefault("description", f"What {out['title']} is and why it matters.")
        if not out.get("children"):
            out.setdefault("concepts", [f"{out['title']} basics", "Common pitfalls", "When to use it"])
            out.setdefault("outcomes", [f"Explain and use {out['title']}"])
            out.setdefault("approach", "Read the section, then build a small example.")
    return out


ROADMAP = deep(
    [
        {
            "title": "Containers",
            "guide_md": "Learn images and containers.",
            "milestone": "Containerise a small app",
            "topics": [
                {"title": "Images", "est_hours": 4},
                {
                    "title": "Networking",
                    "est_hours": 6,
                    "subtopics": [{"title": "Bridge", "est_hours": 2}, {"title": "Ports", "est_hours": 2}],
                },
            ],
        },
        {"title": "Orchestration", "topics": [{"title": "Pods", "est_hours": 8}]},
    ]
)


async def call(client: Client, tool: str, args: dict[str, Any] | None = None) -> Any:
    result = await client.call_tool(tool, args or {})
    assert not result.is_error, result.content
    data = result.structured_content
    return data.get("result", data) if isinstance(data, dict) else data


async def call_error(client: Client, tool: str, args: dict[str, Any]) -> str:
    result = await client.call_tool(tool, args)
    assert result.is_error
    return " ".join(getattr(c, "text", "") for c in result.content)


async def test_goal_lifecycle_and_coverage() -> None:
    async with Client(build_server()) as client:
        goal = await call(client, "create_goal", {"title": "Learn Docker", "hours_per_week": 6})
        assert goal["status"] == "draft"
        counts = await call(client, "set_goal_structure", {"goal_id": goal["id"], "modules": ROADMAP})
        assert counts == {"modules": 2, "topics": 4, "nodes": 5, "gaps": []}

        # Activation needs the learner's approval
        assert "approval" in await call_error(
            client, "activate_goal", {"goal_id": goal["id"], "learner_approved": False}
        )
        active = await call(client, "activate_goal", {"goal_id": goal["id"], "learner_approved": True})
        assert active["status"] == "active"

        # Active goals cannot be restructured directly
        msg = await call_error(client, "set_goal_structure", {"goal_id": goal["id"], "modules": ROADMAP})
        assert "proposed and approved" in msg

        # Weight lives on leaves: Images 4h, Bridge 2h, Ports 2h, Pods 8h = 16h
        tree = await call(client, "get_goal_tree", {"goal_id": goal["id"]})
        images = tree["modules"][0]["topics"][0]
        with session_scope() as s:
            s.add(MasteryEvent(topic_id=images["id"], level=Mastery.APPLIED, evidence="built an image"))
        snap = await call(client, "get_progress_snapshot", {"goal_id": goal["id"]})
        assert snap["hours_total"] == 16
        assert snap["coverage_pct"] == 25.0
        assert snap["topics_by_mastery"]["applied"] == 1
        assert snap["modules"][0]["coverage_pct"] == 50.0


async def test_notes_and_action_log() -> None:
    async with Client(build_server()) as client:
        goal = await call(client, "create_goal", {"title": "Learn Docker"})
        await call(client, "set_goal_structure", {"goal_id": goal["id"], "modules": ROADMAP})
        tree = await call(client, "get_goal_tree", {"goal_id": goal["id"]})
        topic_id = tree["modules"][0]["topics"][0]["id"]

        assert await call(client, "read_note_sheet", {"topic_id": topic_id}) == ""
        saved = await call(client, "upsert_note_sheet", {"topic_id": topic_id, "markdown": "# Images\n\nLayers."})
        assert saved["path"] == "learn-docker/01-containers/images.md"
        assert "Layers." in await call(client, "read_note_sheet", {"topic_id": topic_id})

        log = await call(client, "get_action_log", {"limit": 10})
        assert [a["tool"] for a in log][:3] == ["upsert_note_sheet", "set_goal_structure", "create_goal"]


async def test_preferences_and_prompts() -> None:
    async with Client(build_server()) as client:
        await call(client, "update_preferences", {"changes": {"default_hours": 3, "preferred_modes": ["code"]}})
        profile = await call(client, "get_learner_profile")
        assert profile["default_hours"] == 3
        assert profile["preferred_modes"] == ["code"]
        prompts = await client.list_prompts()
        assert {p.name for p in prompts.prompts} == {
            "build_roadmap",
            "roadmap_from_video",
            "plan_day",
            "log_day",
            "recheck_logs",
            "review_goal",
            "weekly_review",
            "quiz_me",
            "organize_notes",
        }
