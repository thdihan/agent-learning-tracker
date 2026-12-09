import pytest
from mcp import Client
from test_mcp_tools import call

from learning_tracker.demo import DEMO_DRAFT, DEMO_GOAL, DemoExists, seed_demo
from learning_tracker.mcp_server import build_server


async def _check() -> None:
    async with Client(build_server()) as client:
        overview = await call(client, "get_overview")
        goals = {g["title"]: g for g in overview["goals"]}
        assert len(overview["goals"]) == 2  # a reset replaces the demo, it does not add a second copy
        demo, draft = goals[DEMO_GOAL], goals[DEMO_DRAFT]
        assert demo["status"] == "active" and draft["status"] == "draft" and draft["gaps"] == 0
        assert demo["open_proposals"] == 1 and demo["plan_today"] == {"blocks": 3, "done": 1, "skipped": 0}
        report = await call(client, "get_progress_report", {"goal_id": demo["id"]})
        assert report["coverage_pct"] > 10 and len(report["series"]) >= 20
        assert report["pace"]["status"] in ("on_track", "behind")
        sheets = await call(client, "list_note_sheets", {"goal_id": demo["id"]})
        assert len(sheets) == 1
        focuses = {
            f["title"]: f for f in await call(client, "list_focuses", {"goal_id": demo["id"], "include_closed": True})
        }
        core, oop, nxt = (
            focuses["Core language"],
            focuses["Classes and the data model"],
            focuses["Generators and async"],
        )
        assert (core["status"], core["done"], core["total"]) == ("closed", 5, 5)
        assert (oop["status"], oop["done"], oop["total"]) == ("active", 6, 10)
        assert oop["next"]["title"] == "Inheritance and super()"
        assert [i["round"] for i in oop["items"] if i["title"] == "Decorators"] == [2]
        assert nxt["status"] == "proposed" and nxt["created_by"] == "agent"


def test_demo_seeds_and_resets() -> None:
    first = seed_demo()
    import anyio

    anyio.run(_check)
    with pytest.raises(DemoExists):
        seed_demo()
    second = seed_demo(reset=True)
    assert second["logs"] == first["logs"]
    anyio.run(_check)
