"""The learner edits a roadmap by hand: goals, modules and topics, in place.

Agents change an active roadmap only through proposals the learner approves. The learner is the
approver, so their own edits apply directly, on drafts and active goals alike. Edits keep topic ids,
so plans, logs and notes stay linked. On an active goal every edit is a new goal version.

Each edit returns the undo record for ``record_action``: a snapshot of the goal's modules and topics
before the change (``snapshot``), which ``restore`` puts back.
"""

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from . import services
from .models import (
    FocusItem,
    Goal,
    GoalVersion,
    ItemCheck,
    Mastery,
    MasteryEvent,
    Module,
    NoteSheet,
    PlanBlock,
    Topic,
    utcnow,
)
from .notes_repo import slugify
from .services import DomainError, SectionIn, SourceRef, Text, TopicIn

# --- inputs ---------------------------------------------------------------------------------


class GoalEdit(BaseModel):
    """Only the fields sent are changed; send target_date or hours_per_week as null to clear them."""

    title: Text | None = Field(default=None, min_length=1)
    description: Text | None = None
    target_date: date | None = None
    hours_per_week: float | None = Field(default=None, gt=0, le=100)


class ModuleEdit(BaseModel):
    title: Text | None = Field(default=None, min_length=1)
    milestone: Text | None = None
    guide_md: Text | None = None


class ModuleNew(BaseModel):
    title: Text = Field(min_length=1)
    milestone: Text = ""
    guide_md: Text = ""
    after_module_id: int | None = None


class TopicEdit(BaseModel):
    title: Text | None = Field(default=None, min_length=1)
    est_hours: float | None = Field(default=None, gt=0)
    description: Text | None = None
    concepts: list[Text] | None = None
    outcomes: list[Text] | None = None
    approach: Text | None = None
    sources: list[SourceRef] | None = None


class TopicNew(BaseModel):
    topic: TopicIn
    parent_topic_id: int | None = Field(default=None, description="The section to add it to.")
    after_topic_id: int | None = None


class SectionNew(BaseModel):
    section: SectionIn
    parent_section_id: int | None = Field(default=None, description="Make it a subsection of this section.")
    after_id: int | None = None


Direction = Literal["up", "down"]


# --- snapshot and undo ------------------------------------------------------------------------

_TOPIC_FIELDS = (
    "title",
    "position",
    "est_hours",
    "description",
    "concepts",
    "outcomes",
    "approach",
    "source_refs",
    "parent_id",
    "kind",
    "removed",
)
_MODULE_FIELDS = ("title", "position", "milestone", "guide_md", "removed")
_GOAL_FIELDS = ("title", "description", "target_date", "hours_per_week", "version", "status")


def _jsonable(value: Any) -> Any:
    return value.isoformat() if isinstance(value, date) else value


def snapshot(s: Session, goal_id: int) -> dict[str, Any]:
    """Everything an edit can change, as it is now: undo puts it back."""
    goal = services.get_goal(s, goal_id)
    modules = list(s.exec(select(Module).where(Module.goal_id == goal_id)).all())
    topics = list(s.exec(select(Topic).join(Module).where(Module.goal_id == goal_id)).all())
    topic_ids = [t.id for t in topics]
    last_event = s.exec(
        select(MasteryEvent.id).where(col(MasteryEvent.topic_id).in_(topic_ids)).order_by(col(MasteryEvent.id).desc())
    ).first()
    return {
        "kind": "roadmap",
        "goal_id": goal_id,
        "goal": {f: _jsonable(getattr(goal, f)) for f in _GOAL_FIELDS},
        "modules": [{"id": m.id, **{f: getattr(m, f) for f in _MODULE_FIELDS}} for m in modules],
        "topics": [{"id": t.id, **{f: getattr(t, f) for f in _TOPIC_FIELDS}} for t in topics],
        "last_event_id": last_event or 0,
    }


def restore(s: Session, spec: dict[str, Any]) -> str:
    """Put a goal's roadmap back as ``snapshot`` saw it. New modules and topics go away (removed
    softly when something already points at them), mastery carried over by a split is voided, and
    the goal returns to its earlier version."""
    goal = services.get_goal(s, spec["goal_id"])
    goal_id = goal.id or 0
    known_modules = {m["id"]: m for m in spec["modules"]}
    known_topics = {t["id"]: t for t in spec["topics"]}
    topics = list(s.exec(select(Topic).join(Module).where(Module.goal_id == goal_id)).all())
    modules = list(s.exec(select(Module).where(Module.goal_id == goal_id)).all())

    events = s.exec(
        select(MasteryEvent).where(
            col(MasteryEvent.topic_id).in_([t.id for t in topics]),
            col(MasteryEvent.id) > spec["last_event_id"],
            col(MasteryEvent.voided_at).is_(None),
        )
    ).all()
    for ev in events:
        ev.voided_at = utcnow()
        s.add(ev)

    for t in topics:
        if t.id in known_topics:
            for f, v in known_topics[t.id].items():
                if f != "id":
                    setattr(t, f, v)
            s.add(t)
    new_topics = [t for t in topics if t.id not in known_topics]
    by_id = {t.id: t for t in topics}

    def depth(t: Topic) -> int:
        d = 0
        while t.parent_id is not None and t.parent_id in by_id:
            t, d = by_id[t.parent_id], d + 1
        return d

    for t in sorted(new_topics, key=depth, reverse=True):  # children before their parents
        if _referenced(s, t.id or 0):
            t.removed = True
            s.add(t)
        else:
            s.delete(t)
    s.flush()
    for m in modules:
        if m.id in known_modules:
            for f, v in known_modules[m.id].items():
                if f != "id":
                    setattr(m, f, v)
            s.add(m)
        elif s.exec(select(Topic.id).where(Topic.module_id == m.id)).first() is None:
            s.delete(m)
        else:
            m.removed = True
            s.add(m)

    g = spec["goal"]
    goal.title, goal.description = g["title"], g["description"]
    goal.target_date = date.fromisoformat(g["target_date"]) if g["target_date"] else None
    goal.hours_per_week, goal.status = g["hours_per_week"], g["status"]
    for v in s.exec(select(GoalVersion).where(GoalVersion.goal_id == goal_id, GoalVersion.version > g["version"])):
        s.delete(v)
    goal.version = g["version"]
    s.add(goal)
    s.flush()
    if goal.status == "active":
        services.refresh_snapshots(s, goal_id, since=services.today(s))
    return f"'{goal.title}' is back as it was before that edit."


def _referenced(s: Session, topic_id: int) -> bool:
    for model, column in (
        (PlanBlock, PlanBlock.topic_id),
        (MasteryEvent, MasteryEvent.topic_id),
        (FocusItem, FocusItem.topic_id),
        (ItemCheck, ItemCheck.topic_id),
    ):
        if s.exec(select(model.id).where(column == topic_id)).first() is not None:
            return True
    return s.exec(select(NoteSheet.id).where(NoteSheet.topic_id == topic_id)).first() is not None


# --- helpers ----------------------------------------------------------------------------------


def _bump(s: Session, goal: Goal, what: str) -> None:
    """An active goal's roadmap changed: record a new version. Drafts have no versions yet."""
    if goal.status != "active":
        return
    goal.version += 1
    s.add(goal)
    s.add(GoalVersion(goal_id=goal.id or 0, version=goal.version, reason=f"Edited by you: {what}", diff={"by": "you"}))
    s.flush()
    services.refresh_snapshots(s, goal.id or 0, since=services.today(s))


def _module(s: Session, module_id: int) -> tuple[Module, Goal]:
    module = s.get(Module, module_id)
    if module is None or module.removed:
        raise DomainError(f"No module with id {module_id}.")
    return module, services.get_goal(s, module.goal_id)


def _topic(s: Session, topic_id: int) -> tuple[Topic, Module, Goal]:
    topic = s.get(Topic, topic_id)
    if topic is None or topic.removed:
        raise DomainError(f"No topic with id {topic_id}.")
    module, goal = _module(s, topic.module_id)
    return topic, module, goal


def _live_children(s: Session, topic: Topic) -> list[Topic]:
    return list(
        s.exec(
            select(Topic)
            .where(Topic.parent_id == topic.id, col(Topic.removed).is_(False))
            .order_by(col(Topic.position))
        ).all()
    )


def _check_size(title: str, hours: float) -> None:
    limit = services.max_topic_hours()
    if hours > limit:
        raise DomainError(
            f"'{title}' is {hours:g} h. A topic can be at most {limit:g} h so it fits one day's plan: "
            "split it into smaller topics."
        )


def _depth(s: Session, topic: Topic | None) -> int:
    """How deep a node sits under its module (1 = directly in the module, 0 for no node)."""
    d = 0
    while topic is not None:
        d += 1
        topic = s.get(Topic, topic.parent_id) if topic.parent_id is not None else None
    return d


def _check_topic_in(t_in: TopicIn, depth: int = 1) -> None:
    problems = services.nesting_problems(t_in, t_in.title, depth)
    if problems:
        raise DomainError("; ".join(problems) + ".")
    for leaf in services._leaves_in([t_in]):
        _check_size(leaf.title, leaf.est_hours)


def topic_warnings(topic: Topic, is_parent: bool = False) -> list[str]:
    """What an agent would have to add before approval. For the learner it is only advice."""
    if topic.kind == "section" or is_parent:
        return []
    warnings = []
    if not topic.description.strip():
        warnings.append("add a description (what it is and why it matters)")
    if len([c for c in topic.concepts if c.strip()]) < services.MIN_CONCEPTS:
        warnings.append(f"list at least {services.MIN_CONCEPTS} concepts to understand")
    if not any(o.strip() for o in topic.outcomes):
        warnings.append("add at least one outcome you can check")
    if not topic.approach.strip():
        warnings.append("describe how to proceed (order, what to read, exercises)")
    return warnings


def _reorder(items: list[Any], item: Any, direction: Direction) -> bool:
    i = items.index(item)
    j = i - 1 if direction == "up" else i + 1
    if not 0 <= j < len(items):
        return False
    items[i], items[j] = items[j], items[i]
    for pos, x in enumerate(items):
        x.position = pos
    return True


# --- goals -----------------------------------------------------------------------------------


def update_goal(s: Session, goal_id: int, edit: GoalEdit) -> Goal:
    goal = services.get_goal(s, goal_id)
    sent = edit.model_fields_set
    if "title" in sent and edit.title is not None:
        goal.title = edit.title.strip()
    if "description" in sent and edit.description is not None:
        goal.description = edit.description.strip()
    if "target_date" in sent:
        goal.target_date = edit.target_date
    if "hours_per_week" in sent:
        goal.hours_per_week = edit.hours_per_week
    s.add(goal)
    s.flush()
    return goal


def approve_draft(s: Session, goal_id: int) -> Goal:
    """The learner approves their draft. Size limits hold; missing detail is their call."""
    goal = services.get_goal(s, goal_id)
    if goal.status == "active":
        return goal
    topics = services._leaf_topics(services._goal_topics(s, goal_id))
    if not topics:
        raise DomainError("Add at least one module with a topic before approving the roadmap.")
    for t in topics:
        _check_size(t.title, t.est_hours)
    goal.status = "active"
    s.add(goal)
    s.add(GoalVersion(goal_id=goal_id, version=goal.version, reason="Roadmap approved by the learner", diff={}))
    s.flush()
    return goal


# --- modules ---------------------------------------------------------------------------------


def add_module(s: Session, goal_id: int, new: ModuleNew) -> Module:
    goal = services.get_goal(s, goal_id)
    modules = list(
        s.exec(
            select(Module)
            .where(Module.goal_id == goal_id, col(Module.removed).is_(False))
            .order_by(col(Module.position))
        ).all()
    )
    after = next((m for m in modules if m.id == new.after_module_id), None)
    position = after.position + 1 if after else (max((m.position for m in modules), default=-1) + 1)
    for m in modules:
        if m.position >= position:
            m.position += 1
            s.add(m)
    taken = set(s.exec(select(Module.slug).where(Module.goal_id == goal_id)).all())
    base = slugify(new.title)
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    module = Module(
        goal_id=goal_id,
        title=new.title.strip(),
        slug=slug,
        position=position,
        milestone=new.milestone.strip(),
        guide_md=new.guide_md.strip(),
    )
    s.add(module)
    s.flush()
    _bump(s, goal, f"added module '{module.title}'")
    return module


def update_module(s: Session, module_id: int, edit: ModuleEdit) -> Module:
    module, goal = _module(s, module_id)
    if edit.title is not None:
        module.title = edit.title.strip()  # the slug (and the notes folder) stays
    if edit.milestone is not None:
        module.milestone = edit.milestone.strip()
    if edit.guide_md is not None:
        module.guide_md = edit.guide_md.strip()
    s.add(module)
    s.flush()
    _bump(s, goal, f"edited module '{module.title}'")
    return module


def move_module(s: Session, module_id: int, direction: Direction) -> Module:
    module, goal = _module(s, module_id)
    modules = list(
        s.exec(
            select(Module)
            .where(Module.goal_id == goal.id, col(Module.removed).is_(False))
            .order_by(col(Module.position))
        ).all()
    )
    if not _reorder(modules, module, direction):
        raise DomainError(f"'{module.title}' is already the {'first' if direction == 'up' else 'last'} module.")
    for m in modules:
        s.add(m)
    s.flush()
    _bump(s, goal, f"moved module '{module.title}' {direction}")
    return module


def remove_module(s: Session, module_id: int) -> Module:
    module, goal = _module(s, module_id)
    if goal.status == "active":
        others = s.exec(
            select(Topic.id)
            .join(Module)
            .where(Module.goal_id == goal.id, Module.id != module.id, col(Module.removed).is_(False))
            .where(col(Topic.removed).is_(False))
        ).first()
        if others is None:
            raise DomainError("An active roadmap needs at least one topic. Add another module first.")
    module.removed = True
    s.add(module)
    s.flush()
    _bump(s, goal, f"removed module '{module.title}'")
    return module


# --- topics ----------------------------------------------------------------------------------


def _parent_section(s: Session, module: Module, parent_id: int | None) -> Topic | None:
    if parent_id is None:
        return None
    parent, p_module, _ = _topic(s, parent_id)
    if p_module.id != module.id:
        raise DomainError("It goes in the same module as its section.")
    if parent.kind != "section":
        raise DomainError(
            f"'{parent.title}' is a topic, and topics are atomic. Add beside it, or put both in a section."
        )
    return parent


def add_topic(s: Session, module_id: int, new: TopicNew) -> Topic:
    module, goal = _module(s, module_id)
    parent = _parent_section(s, module, new.parent_topic_id)
    _check_topic_in(new.topic, _depth(s, parent) + 1)
    topic = services._insert_topic(s, module.id or 0, new.topic, parent, new.after_topic_id)
    _bump(s, goal, f"added {'section' if topic.kind == 'section' else 'topic'} '{topic.title}'")
    return topic


def add_section(s: Session, module_id: int, new: SectionNew) -> Topic:
    """A section groups topics; it can start empty and get its topics later."""
    module, goal = _module(s, module_id)
    parent = _parent_section(s, module, new.parent_section_id)
    node = new.section.as_node()
    _check_topic_in(node, _depth(s, parent) + 1)
    section = services._insert_topic(s, module.id or 0, node, parent, new.after_id)
    _bump(s, goal, f"added section '{section.title}'")
    return section


def update_topic(s: Session, topic_id: int, edit: TopicEdit) -> Topic:
    topic, _module_row, goal = _topic(s, topic_id)
    if topic.kind == "section":
        if any(f is not None for f in (edit.est_hours, edit.concepts, edit.outcomes, edit.approach, edit.sources)):
            raise DomainError(f"'{topic.title}' is a section: only its title and description change. Edit its topics.")
    elif edit.est_hours is not None:
        _check_size(edit.title or topic.title, edit.est_hours)
    if edit.title is not None:
        topic.title = edit.title.strip()  # the slug (and the note's path) stays
    if edit.est_hours is not None:
        topic.est_hours = edit.est_hours
    if edit.description is not None:
        topic.description = edit.description.strip()
    if edit.concepts is not None:
        topic.concepts = [c.strip() for c in edit.concepts if c.strip()]
    if edit.outcomes is not None:
        topic.outcomes = [o.strip() for o in edit.outcomes if o.strip()]
    if edit.approach is not None:
        topic.approach = edit.approach.strip()
    if edit.sources is not None:
        topic.source_refs = services._source_refs(
            s, TopicIn(title=topic.title, est_hours=topic.est_hours, sources=edit.sources)
        )
    s.add(topic)
    s.flush()
    _bump(s, goal, f"edited {'section' if topic.kind == 'section' else 'topic'} '{topic.title}'")
    return topic


def move_topic(s: Session, topic_id: int, direction: Direction) -> Topic:
    topic, module, goal = _topic(s, topic_id)
    siblings = list(
        s.exec(
            select(Topic)
            .where(Topic.module_id == module.id, Topic.parent_id == topic.parent_id, col(Topic.removed).is_(False))
            .order_by(col(Topic.position))
        ).all()
    )
    if not _reorder(siblings, topic, direction):
        raise DomainError(f"'{topic.title}' is already {'first' if direction == 'up' else 'last'} here.")
    for t in siblings:
        s.add(t)
    s.flush()
    _bump(s, goal, f"moved topic '{topic.title}' {direction}")
    return topic


def remove_topic(s: Session, topic_id: int) -> Topic:
    topic, _module_row, goal = _topic(s, topic_id)
    if goal.status == "active":
        all_topics = services._live(services._goal_topics(s, goal.id or 0))
        leaves = [t for t in all_topics if t.kind != "section"]
        gone = {t.id for t in services._descendant_leaves(topic, all_topics)}
        if all(t.id in gone for t in leaves):
            raise DomainError("An active roadmap needs at least one topic. Add another before removing this one.")
    topic.removed = True
    s.add(topic)
    s.flush()
    _bump(s, goal, f"removed {'section' if topic.kind == 'section' else 'topic'} '{topic.title}'")
    return topic


def split_topic(s: Session, topic_id: int, parts: list[TopicIn]) -> Topic:
    """Topics are atomic, so a topic that is too big splits into smaller sibling topics in its place:
    the parts go right after it in the same section, it is removed (softly), and progress already
    made carries over to each part, so coverage does not drop for work done. Returns the parts'
    section, or the first part when the topic sat directly in the module."""
    topic, module, goal = _topic(s, topic_id)
    if topic.kind == "section":
        raise DomainError(f"'{topic.title}' is a section: split one of its topics instead.")
    if len(parts) < 2:
        raise DomainError("Split into at least two topics.")
    for p in parts:
        if p.is_section:
            raise DomainError("Each part is a topic of its own: parts cannot hold topics.")
        _check_size(p.title, p.est_hours)
    parent = s.get(Topic, topic.parent_id) if topic.parent_id is not None else None
    level = services.current_mastery(s, [topic.id or 0])[topic.id or 0]
    day = services.today(s)
    after = topic.id
    first: Topic | None = None
    for p in parts:
        sub = services._insert_topic(s, module.id or 0, p, parent, after)
        first = first or sub
        after = sub.id
        if level != Mastery.NOT_STARTED:
            s.add(
                MasteryEvent(
                    topic_id=sub.id or 0,
                    day=day,
                    level=level,
                    evidence=f"Carried over when '{topic.title}' was split",
                    evidence_kind="split",
                    learner_confirmed=True,
                    set_by="you",
                )
            )
    topic.removed = True
    s.add(topic)
    s.flush()
    _bump(s, goal, f"split '{topic.title}' into {len(parts)} topics")
    assert first is not None
    return parent or first
