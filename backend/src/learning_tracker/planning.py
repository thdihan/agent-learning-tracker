"""The learner plans a day by hand: start a plan, add roadmap topics or free blocks, edit them.

Agents plan through ``create_daily_plan``, which refuses a plan that breaks the planning rules
(steps, sources, hours adding up). The learner may break them: here they come back as warnings.
What keeps the data sound still holds: blocks point at topics of the goal and real resources.

Every edit records the whole plan before it (``undo.plan_before``), so undo puts it back.
"""

from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator
from sqlmodel import Session, col, select

from . import services
from .models import DailyPlan, Mastery, Module, PlanBlock, PlanMode, Resource, Topic, utcnow
from .services import BlockIn, BlockSource, DomainError, Text

ADDED_FROM_ROADMAP = "Added by you from the roadmap"

# What to do with a topic next, by how far you got with it.
MODE_FOR_LEVEL = {
    Mastery.NOT_STARTED: PlanMode.LEARN,
    Mastery.INTRODUCED: PlanMode.PRACTICE,
    Mastery.PRACTICED: PlanMode.PROJECT,
    Mastery.APPLIED: PlanMode.REVISE,
}


class PlanEdit(BaseModel):
    hours: float | None = Field(default=None, gt=0, le=16)
    mode: PlanMode | None = None
    window: Text | None = None
    summary: Text | None = None


class BlockEdit(BaseModel):
    """Only the fields sent change. Send topic_id as null to unlink the block from its topic."""

    title: Text | None = Field(default=None, min_length=1)
    minutes: int | None = Field(default=None, ge=5, le=480)
    mode: PlanMode | None = None
    topic_id: int | None = None
    deliverable: Text | None = None
    start: str | None = None
    reason: Text | None = None
    steps: list[Text] | None = None
    sources: list[BlockSource] | None = None

    @field_validator("start")
    @classmethod
    def _clock_time(cls, value: str | None) -> str | None:
        return BlockIn._clock_time(value) if value else value


# --- reading -----------------------------------------------------------------------------------


def _plan_for(s: Session, goal_id: int, day: date) -> DailyPlan | None:
    return s.exec(select(DailyPlan).where(DailyPlan.goal_id == goal_id, DailyPlan.day == day)).first()


def _blocks(s: Session, plan: DailyPlan) -> list[PlanBlock]:
    return list(s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id).order_by(col(PlanBlock.position))).all())


def _block(s: Session, block_id: int) -> tuple[PlanBlock, DailyPlan]:
    block = s.get(PlanBlock, block_id)
    plan = s.get(DailyPlan, block.plan_id) if block else None
    if block is None or plan is None:
        raise DomainError(f"No plan block with id {block_id}.")
    return block, plan


def plan_warnings(s: Session, plan: DailyPlan) -> list[str]:
    """What an agent's plan would be refused for. For the learner it is advice."""
    blocks = _blocks(s, plan)
    warnings = []
    planned, target = sum(b.minutes for b in blocks), plan.hours * 60
    if blocks and abs(planned - target) > target * services.PLAN_TOLERANCE:
        warnings.append(f"The blocks add up to {planned} min; your target is {target:g} min.")
    for b in blocks:
        if b.minutes >= services.STEPS_FROM_MINUTES and len(b.steps) < services.MIN_STEPS:
            warnings.append(f"'{b.title}': a few concrete steps make it easier to start.")
        if b.mode in (PlanMode.LEARN, PlanMode.REVISE) and not b.sources:
            warnings.append(f"'{b.title}': say what to study from.")
    over = services.budget_warning(s, plan.goal_id, plan.hours, plan.day)
    if over:
        warnings.append(over)
    return warnings


def candidates(s: Session, goal_id: int, limit: int = 6) -> list[dict[str, Any]]:
    """The next topics on the roadmap to add to a day: unfinished, in roadmap order, not planned today."""
    services.get_goal(s, goal_id)
    plan = _plan_for(s, goal_id, services.today(s))
    planned = {b.topic_id for b in _blocks(s, plan)} if plan else set()
    leaves = services._leaf_topics(services._goal_topics(s, goal_id))
    mastery = services.current_mastery(s, [t.id or 0 for t in leaves])
    _, paths = services._topic_paths(s, goal_id)
    out = []
    for t in leaves:
        level = mastery[t.id or 0]
        if level == Mastery.APPLIED or t.id in planned:
            continue
        out.append(
            {
                "topic_id": t.id,
                "title": t.title,
                "path": (paths.get(t.id or 0) or "").rsplit(" › ", 1)[0] or None,  # where it sits, without its title
                "est_hours": t.est_hours,
                "mastery": int(level),
                "mode": MODE_FOR_LEVEL[level].value,
            }
        )
        if len(out) == limit:
            break
    return out


# --- the plan ----------------------------------------------------------------------------------


def start_plan(s: Session, goal_id: int, hours: float | None = None, day: date | None = None) -> DailyPlan:
    goal = services.get_goal(s, goal_id)
    if goal.status != "active":
        raise DomainError("Plans are for active goals. Approve the roadmap first.")
    services.check_not_paused(goal)
    day = day or services.today(s)
    plan = _plan_for(s, goal_id, day)
    if plan is not None:
        return plan
    profile = services.get_profile(s)
    plan = DailyPlan(
        goal_id=goal_id,
        day=day,
        hours=hours or services.default_plan_hours(s, goal_id, day),
        window=profile.preferred_window,
        mode=PlanMode.MIXED,
    )
    s.add(plan)
    s.flush()
    return plan


def update_plan(s: Session, plan_id: int, edit: PlanEdit) -> DailyPlan:
    plan = s.get(DailyPlan, plan_id)
    if plan is None:
        raise DomainError(f"No plan with id {plan_id}.")
    for field in ("hours", "mode", "window", "summary"):
        value = getattr(edit, field)
        if value is not None:
            setattr(plan, field, value.strip() if isinstance(value, str) else value)
    plan.updated_at = utcnow()
    s.add(plan)
    s.flush()
    return plan


def _check_links(s: Session, plan: DailyPlan, topic_id: int | None, sources: list[BlockSource]) -> None:
    if topic_id is not None:
        topic = s.get(Topic, topic_id)
        module = s.get(Module, topic.module_id) if topic else None
        if topic is None or topic.removed or module is None or module.goal_id != plan.goal_id:
            raise DomainError(f"Topic {topic_id} is not part of this goal.")
    for src in sources:
        if src.resource_id is None:
            continue
        resource = s.get(Resource, src.resource_id)
        if resource is None:
            raise DomainError(f"'{src.title}': resource {src.resource_id} does not exist.")
        if src.section is not None and not 0 <= src.section < len(resource.outline):
            raise DomainError(f"'{src.title}': resource {src.resource_id} has no section {src.section}.")


def _sources_json(sources: list[BlockSource]) -> list[dict[str, Any]]:
    return [src.model_dump(exclude_defaults=True) | {"title": src.title} for src in sources]


def _touch(s: Session, plan: DailyPlan) -> None:
    plan.updated_at = utcnow()
    s.add(plan)
    s.flush()


def add_block(s: Session, plan_id: int, b: BlockIn) -> PlanBlock:
    plan = s.get(DailyPlan, plan_id)
    if plan is None:
        raise DomainError(f"No plan with id {plan_id}.")
    _check_links(s, plan, b.topic_id, b.sources)
    blocks = _blocks(s, plan)
    block = PlanBlock(
        plan_id=plan_id,
        topic_id=b.topic_id,
        position=max((x.position for x in blocks), default=-1) + 1,
        title=b.title.strip(),
        start=b.start or _next_start(blocks),
        minutes=b.minutes,
        mode=b.mode,
        deliverable=b.deliverable.strip(),
        reason=b.reason.strip(),
        steps=[x.strip() for x in b.steps if x.strip()],
        sources=_sources_json(b.sources),
    )
    s.add(block)
    _touch(s, plan)
    return block


def _next_start(blocks: list[PlanBlock]) -> str:
    """Right after the last block, when that one has a start time."""
    if not blocks or not blocks[-1].start:
        return ""
    end = datetime.strptime(blocks[-1].start, "%H:%M") + timedelta(minutes=blocks[-1].minutes)
    return end.strftime("%H:%M") if end.day == 1 else ""


def block_from_topic(s: Session, topic: Topic) -> BlockIn:
    """A first draft of a block for one roadmap topic, from what the topic already says."""
    level = services.current_mastery(s, [topic.id or 0])[topic.id or 0]
    mode = MODE_FOR_LEVEL[level]
    minutes = max(5, min(480, round(min(topic.est_hours, services.max_topic_hours()) * 60 / 5) * 5))
    verb = {PlanMode.LEARN: "Understand", PlanMode.REVISE: "Revise", PlanMode.PROJECT: "Apply"}.get(mode, "Practise")
    steps = [f"{verb}: {c}" for c in topic.concepts[:6]]
    if topic.outcomes:
        steps.append(f"Check you can: {topic.outcomes[0]}")
    resources = {
        r.id: r
        for r in s.exec(
            select(Resource).where(col(Resource.id).in_([ref.get("resource_id") for ref in topic.source_refs]))
        ).all()
    }
    sources = []
    for ref in topic.source_refs:
        if ref.get("resource_id") not in resources:
            continue
        label = services._source_label(resources, ref)
        sources.append(
            BlockSource(
                title=label["title"],
                resource_id=ref["resource_id"],
                section=ref.get("section"),
                note=ref.get("note") or "",
                url=label["location"] if str(label["location"]).startswith(("http://", "https://")) else "",
            )
        )
    return BlockIn(
        title=topic.title,
        minutes=minutes,
        mode=mode,
        topic_id=topic.id,
        deliverable=topic.outcomes[0] if topic.outcomes else "",
        reason=ADDED_FROM_ROADMAP,
        steps=steps,
        sources=sources,
    )


def add_topic_today(s: Session, goal_id: int, topic_id: int) -> tuple[DailyPlan, PlanBlock]:
    """Add one roadmap topic to today's plan as a block, starting the plan when there is none."""
    topic = s.get(Topic, topic_id)
    module = s.get(Module, topic.module_id) if topic else None
    if topic is None or topic.removed or module is None or module.removed or module.goal_id != goal_id:
        raise DomainError(f"Topic {topic_id} is not part of this goal.")
    if topic.id not in {t.id for t in services._leaf_topics(services._goal_topics(s, goal_id))}:
        raise DomainError(f"'{topic.title}' is a section: add one of its topics instead.")
    plan = start_plan(s, goal_id)
    if any(b.topic_id == topic_id for b in _blocks(s, plan)):
        raise DomainError(f"'{topic.title}' is already in today's plan.")
    return plan, add_block(s, plan.id or 0, block_from_topic(s, topic))


def update_block(s: Session, block_id: int, edit: BlockEdit) -> PlanBlock:
    block, plan = _block(s, block_id)
    sent = edit.model_fields_set
    _check_links(s, plan, edit.topic_id if "topic_id" in sent else None, edit.sources or [])
    for field in ("title", "minutes", "mode", "deliverable", "start", "reason"):
        value = getattr(edit, field)
        if field in sent and value is not None:
            setattr(block, field, value.strip() if isinstance(value, str) else value)
    if "topic_id" in sent:
        block.topic_id = edit.topic_id
    if edit.steps is not None:
        block.steps = [x.strip() for x in edit.steps if x.strip()]
    if edit.sources is not None:
        block.sources = _sources_json(edit.sources)
    s.add(block)
    _touch(s, plan)
    return block


def move_block(s: Session, block_id: int, direction: Literal["up", "down"]) -> PlanBlock:
    block, plan = _block(s, block_id)
    blocks = _blocks(s, plan)
    i = next(k for k, b in enumerate(blocks) if b.id == block.id)
    j = i - 1 if direction == "up" else i + 1
    if not 0 <= j < len(blocks):
        raise DomainError(f"'{block.title}' is already {'first' if direction == 'up' else 'last'}.")
    blocks[i], blocks[j] = blocks[j], blocks[i]
    for pos, b in enumerate(blocks):
        b.position = pos
        s.add(b)
    _touch(s, plan)
    return block


def remove_block(s: Session, block_id: int) -> PlanBlock:
    block, plan = _block(s, block_id)
    s.delete(block)
    _touch(s, plan)
    return block
