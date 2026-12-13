"""Domain services. The MCP tools and the REST API both call these; nothing else writes."""

import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import AfterValidator, AliasChoices, BaseModel, Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema
from sqlalchemy import func, text
from sqlmodel import Session, col, select

from . import coverage
from .config import get_settings
from .models import (
    ActionLog,
    BlockStatus,
    CoverageSnapshot,
    DailyPlan,
    EvidenceKind,
    Goal,
    GoalVersion,
    ItemCheck,
    LearnerProfile,
    LogEntry,
    Mastery,
    MasteryEvent,
    Module,
    NoteSheet,
    PlanBlock,
    PlanMode,
    Resource,
    ResourceChunk,
    Revision,
    RevisionEvent,
    Suggestion,
    SuggestionStatus,
    SuggestionType,
    Topic,
    utcnow,
)
from .notes_repo import slugify


class DomainError(ToolError):
    """A request the rules refuse. The message reaches the agent (MCP) or the dashboard (HTTP 404) as-is."""


# --- inputs -----------------------------------------------------------------


_CODE_SPAN = re.compile(r"(```.*?```|`[^`\n]*`)", re.DOTALL)
_ESCAPED = re.compile(r"\\r\\n|\\n|\\t")


def clean_text(value: str) -> str:
    """Undo double escaping. Agents sometimes send a newline as the two characters backslash and n,
    which would show up literally on the dashboard. Only text with no real line breaks is unescaped,
    and never inside `code`, so a deliberate "\\n" in code survives."""
    if "\n" in value.strip() or not _ESCAPED.search(value):
        return value.strip()
    parts = _CODE_SPAN.split(value)
    for i in range(0, len(parts), 2):
        parts[i] = _ESCAPED.sub(lambda m: "\t" if m.group() == "\\t" else "\n", parts[i])
    return "".join(parts).strip()


Text = Annotated[str, AfterValidator(clean_text)]


class SourceRef(BaseModel):
    resource_id: int
    section: int | None = Field(default=None, description="Index into the resource's outline.")
    note: str = Field(default="", description="e.g. 'pages 40-55' or 'skip the exercises'.")


class TopicIn(BaseModel):
    """An atomic topic: one thing to learn, small enough for one day (at most max_topic_hours)."""

    title: Text = Field(min_length=1, description="A plain name for what is learned, e.g. 'Generators and iterators'.")
    est_hours: float = Field(gt=0, description="Estimated hours to reach 'applied' level (at most 2 h).")
    description: Text = Field(default="", description="One or two sentences: what it is and why it matters here.")
    concepts: list[Text] = Field(
        default_factory=list,
        description="The specific ideas, terms and techniques to understand, e.g. 'iterator protocol', "
        "'yield and generator state', 'itertools'. Write the content itself, not a pointer to a resource.",
    )
    outcomes: list[Text] = Field(
        default_factory=list,
        description="What the learner can do when done, as checkable statements, e.g. "
        "'Write a generator pipeline that streams a 1 GB file'.",
    )
    approach: Text = Field(
        default="",
        description="How to proceed, in Markdown: the order to study the concepts, what to read or watch "
        "(name the section), and the exercises or small builds that prove it.",
    )
    sources: list[SourceRef] = Field(default_factory=list, description="Where to learn it, from ingested resources.")
    # Internal tree form: a section is a node with kind "section" whose children are in `subtopics`.
    # Agents write sections with SectionIn; an older roadmap's topic with subtopics reads as a section.
    subtopics: SkipJsonSchema[list["TopicIn"]] = Field(default_factory=list)
    kind: SkipJsonSchema[Literal["topic", "section"] | None] = None

    @property
    def is_section(self) -> bool:
        return self.kind == "section" or bool(self.subtopics)


class SectionIn(BaseModel):
    """A group of topics inside a module (e.g. 'Learn OOP'). It carries no hours of its own: its
    topics do. A section can hold subsections one level deep (section › subsection › topic)."""

    title: Text = Field(min_length=1, description="A plain name, e.g. 'Object-oriented Python'.")
    description: Text = Field(default="", description="Optional: what this section covers and why.")
    topics: list[TopicIn] = Field(default_factory=list, description="Its atomic topics, in learning order.")
    subsections: list["SectionIn"] = Field(
        default_factory=list, description="Optional groups inside this section; they hold topics only."
    )

    def as_node(self) -> TopicIn:
        """The section in the internal tree form. Its own topics come first, then its subsections."""
        children = [*self.topics, *(sub.as_node() for sub in self.subsections)]
        return TopicIn(
            kind="section",
            title=self.title,
            description=self.description,
            est_hours=max(sum(_leaf_hours(c) for c in children), 0.25),
            subtopics=children,
        )


# Depth rules for roadmap topics: a topic must say what to learn, not only where to read about it.
MIN_CONCEPTS = 3
# module › section › subsection › topic: sections nest at most this deep.
MAX_SECTION_DEPTH = 2


def max_topic_hours() -> float:
    """Largest topic (LT_MAX_TOPIC_HOURS, 2 h by default): one topic fits one day."""
    return get_settings().max_topic_hours


def _leaf_hours(t_in: TopicIn) -> float:
    """Hours a node adds to the goal: a topic's estimate, or the sum of a section's topics."""
    return sum(_leaf_hours(x) for x in t_in.subtopics) if t_in.is_section else t_in.est_hours


def nesting_problems(t_in: TopicIn, path: str, depth: int = 1) -> list[str]:
    """Shape errors that no roadmap may have, draft or not: sections nest two deep, topics not at all.
    ``depth`` is how deep the node sits under its module (1 = directly in the module)."""
    if not t_in.is_section:
        return []
    if depth > MAX_SECTION_DEPTH:
        return [f"{path}: sections nest two levels at most (section › subsection › topic)"]
    problems: list[str] = []
    for sub in t_in.subtopics:
        problems += nesting_problems(sub, f"{path} › {sub.title}", depth + 1)
    return problems


def topic_gaps(t_in: TopicIn, path: str) -> list[str]:
    """What a topic (or a section's topics) still lacks before the roadmap can be approved."""
    gaps: list[str] = []
    if t_in.is_section:
        if not t_in.subtopics:
            gaps.append(f"{path}: add topics to this section")
        for sub in t_in.subtopics:
            gaps += topic_gaps(sub, f"{path} › {sub.title}")
        return gaps
    if not t_in.description.strip():
        gaps.append(f"{path}: add a description (what it is and why it matters)")
    if len([c for c in t_in.concepts if c.strip()]) < MIN_CONCEPTS:
        gaps.append(f"{path}: list at least {MIN_CONCEPTS} concepts to understand")
    if not any(o.strip() for o in t_in.outcomes):
        gaps.append(f"{path}: add at least one outcome the learner can check")
    if not t_in.approach.strip():
        gaps.append(f"{path}: describe how to proceed (order, what to read, exercises)")
    if t_in.est_hours > max_topic_hours():
        gaps.append(
            f"{path}: {t_in.est_hours:g} h is too big for one topic (at most {max_topic_hours():g} h, so it fits "
            "one day's plan); split it into smaller topics"
        )
    return gaps


def roadmap_gaps(modules: list["ModuleIn"]) -> list[str]:
    gaps: list[str] = []
    for m in modules:
        if not m.milestone.strip():
            gaps.append(f"{m.title}: add a milestone that proves the module is done")
        if not m.topics:
            gaps.append(f"{m.title}: add sections with topics")
        for t in m.topics:
            gaps += topic_gaps(t, f"{m.title} › {t.title}")
    return gaps


def roadmap_problems(modules: list["ModuleIn"]) -> list[str]:
    """Shape errors (refused outright) across a whole roadmap."""
    return [p for m in modules for t in m.topics for p in nesting_problems(t, f"{m.title} › {t.title}")]


class ModuleIn(BaseModel):
    """A module: a big area of the goal with a milestone that proves it is done. Put its topics in
    sections (module › section › optional subsection › topic)."""

    title: Text = Field(min_length=1)
    guide_md: Text = Field(
        default="",
        validation_alias=AliasChoices("guide_md", "description"),
        description="A brief idea of the module, in Markdown (also accepted as 'description').",
    )
    milestone: Text = Field(default="", description="A build or check that proves the module is done.")
    sections: list[SectionIn] = Field(default_factory=list, description="The module's sections, in learning order.")
    topics: list[TopicIn] = Field(
        default_factory=list, description="Topics directly in the module, before its sections. Prefer sections."
    )

    @model_validator(mode="after")
    def _sections_into_tree(self) -> "ModuleIn":
        # One tree of nodes from here on: sections become section nodes after the loose topics.
        if self.sections:
            self.topics = [*self.topics, *(sec.as_node() for sec in self.sections)]
            self.sections = []
        return self


class RoadmapDoc(BaseModel):
    """A whole roadmap as one JSON document: what an agent writes for draft_roadmap, and what the
    learner can paste or upload on the dashboard to start a draft."""

    title: Text = Field(min_length=1, description="The goal, e.g. 'Python for backend work'.")
    description: Text = ""
    target_date: date | None = None
    hours_per_week: float | None = Field(default=None, gt=0, le=100)
    modules: list[ModuleIn] = Field(min_length=1)


def _error_path(loc: tuple[Any, ...], data: Any) -> str:
    """A readable place in a roadmap document for a validation error: 'Module "X" › section 2 › topic 3'."""
    parts: list[str] = []
    node = data
    for i, key in enumerate(loc):
        if isinstance(key, int) and isinstance(node, list):
            item = node[key] if key < len(node) else None
            kind = {"modules": "module", "sections": "section", "subsections": "subsection", "topics": "topic"}.get(
                str(loc[i - 1]) if i else "", "item"
            )
            title = item.get("title") if isinstance(item, dict) else None
            parts.append(f"{kind} {key + 1}" + (f" '{title}'" if title else ""))
            node = item
        elif isinstance(node, dict):
            node = node.get(key)
            if key not in ("modules", "sections", "subsections", "topics"):
                parts.append(str(key))
        else:
            parts.append(str(key))
    return " › ".join(parts) or "document"


def check_roadmap_doc(data: Any) -> tuple[RoadmapDoc | None, dict[str, Any]]:
    """Read a roadmap document without writing anything. Returns the parsed document (None when it
    cannot be read) and a report: errors (must fix), gaps (detail an agent must add; advice for the
    learner) and counts."""
    from pydantic import ValidationError

    try:
        doc = RoadmapDoc.model_validate(data)
    except ValidationError as exc:
        errors = [f"{_error_path(tuple(e['loc']), data)}: {e['msg']}" for e in exc.errors()]
        return None, {"ok": False, "errors": errors, "gaps": [], "modules": 0, "sections": 0, "topics": 0, "hours": 0}
    errors = roadmap_problems(doc.modules)
    leaves = [t for m in doc.modules for t in _leaves_in(m.topics)]
    too_big = [
        f"{t.title}: {t.est_hours:g} h is over {max_topic_hours():g} h; split it into smaller topics"
        for t in leaves
        if t.est_hours > max_topic_hours()
    ]
    errors += too_big
    if not leaves:
        errors.append("the roadmap has no topics")
    return doc, {
        "ok": not errors,
        "errors": errors,
        "gaps": [g for g in roadmap_gaps(doc.modules) if "too big" not in g],
        "modules": len(doc.modules),
        "sections": sum(_count_nodes(m.topics) for m in doc.modules) - len(leaves),
        "topics": len(leaves),
        "hours": round(sum(t.est_hours for t in leaves), 2),
    }


HOW_I_LEARN_MAX = 4000
AGENT_NOTES_HEADING = "## Noticed by your agent"


class ProfileIn(BaseModel):
    name: str | None = None
    default_hours: float | None = Field(default=None, gt=0, le=16)
    preferred_window: str | None = None
    preferred_modes: list[str] | None = None
    level: str | None = None
    notes: str | None = None
    how_i_learn: str | None = Field(
        default=None, max_length=HOW_I_LEARN_MAX, description="The learner's 'How I learn' page, in Markdown."
    )
    timezone: str | None = Field(default=None, description="IANA time zone, e.g. 'Asia/Dhaka' or 'Europe/Berlin'.")

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str | None) -> str | None:
        if value is not None:
            try:
                ZoneInfo(value)
            except (ZoneInfoNotFoundError, ValueError) as exc:
                raise ValueError(f"Unknown time zone {value!r}; use an IANA name like 'Asia/Dhaka'.") from exc
        return value


# A match below this confidence counts only after the learner confirms it.
CONFIRM_BELOW = 0.7


class MatchIn(BaseModel):
    topic_id: int = Field(description="An atomic topic of the log's goal (not a section).")
    level: int = Field(ge=1, le=3, description="New mastery: 1 introduced, 2 practiced, 3 applied.")
    confidence: float = Field(ge=0, le=1, description="How sure you are that the log shows this topic at this level.")
    evidence: str = Field(min_length=1, description="The words from the log that show it.")
    evidence_kind: EvidenceKind
    learner_confirmed: bool = Field(
        default=False, description=f"Set only after the learner confirmed a match below {CONFIRM_BELOW} confidence."
    )
    concepts: list[str] = Field(
        default_factory=list,
        description="The topic's concepts this log covers, copied from the topic. Leave out what the log does "
        "not show: the roadmap shows the rest as still open.",
    )
    outcomes: list[str] = Field(
        default_factory=list,
        description="The topic's outcomes this log shows the learner can now do, copied from the topic. "
        "Level 3 (applied) needs every outcome met.",
    )


# A plan's blocks must add up to the target hours within this share.
PLAN_TOLERANCE = 0.10
STUCK_AFTER_DAYS = 7


class BlockSource(BaseModel):
    title: Text = Field(min_length=1, description="What to use, e.g. 'Fluent Python, ch. 17: Iterators, Generators'.")
    url: str = Field(default="", description="A link (http or https), when it is online.")
    resource_id: int | None = Field(default=None, description="An ingested resource, when it is one.")
    section: int | None = Field(default=None, description="Index into that resource's outline.")
    note: Text = Field(default="", description="Which part: 'pages 600-615', '02:12:51-02:40:00', 'skip §3'.")

    @field_validator("url")
    @classmethod
    def _web_link(cls, value: str) -> str:
        value = value.strip()
        if value and not re.match(r"^https?://", value):
            raise ValueError("url must start with http:// or https://")
        return value


# A block this long needs concrete steps; a learn or revise block also says what to study from.
STEPS_FROM_MINUTES = 15
MIN_STEPS = 2


class BlockIn(BaseModel):
    title: Text = Field(min_length=1, description="What to do, e.g. 'Build a two-container bridge network'.")
    minutes: int = Field(ge=5, le=480)
    mode: PlanMode = PlanMode.LEARN
    topic_id: int | None = Field(default=None, description="The roadmap topic this block works on, if any.")
    deliverable: Text = Field(default="", description="A concrete result that shows the block is done.")
    start: str = Field(default="", description="Optional start time 'HH:MM' in the learner's time zone.")
    reason: Text = Field(default="", description="One line on why this block, e.g. 'stuck at introduced for 9 days'.")
    steps: list[Text] = Field(
        default_factory=list,
        description="The learning steps, in order, each specific enough to start on without thinking: the "
        "sub-concepts to cover today, what to read or watch, the exercise to do. 2-6 steps.",
    )
    sources: list[BlockSource] = Field(
        default_factory=list,
        description="What to use in this block: book chapters with pages, video timestamps, docs pages, "
        "ingested resource sections. Required for learn and revise blocks.",
    )

    @field_validator("start")
    @classmethod
    def _clock_time(cls, value: str) -> str:
        if value:
            try:
                datetime.strptime(value, "%H:%M")
            except ValueError as exc:
                raise ValueError("start must be 'HH:MM' (24-hour), e.g. '19:30'.") from exc
        return value


# --- audit & change feed ------------------------------------------------------


ACTORS = ("agent", "you", "ai")


def record_action(
    s: Session,
    tool: str,
    summary: str,
    payload: dict[str, Any] | None = None,
    undo: dict[str, Any] | None = None,
    actor: str = "agent",
) -> None:
    """Log a write and refresh the dashboard. `undo` is what undo_last_action needs to reverse it
    (see undo.py); leave it out and the action cannot be undone. `actor` says who made it:
    "agent" for MCP tools, "you" for the learner on the dashboard, "ai" for Plan with AI."""
    if actor not in ACTORS:
        raise ValueError(f"unknown actor {actor!r}")
    data = dict(payload or {})
    if undo is not None:
        data["undo"] = undo
    s.add(ActionLog(tool=tool, summary=summary, payload=data, actor=actor))
    bump_revision(s)


def bump_revision(s: Session) -> None:
    rev = s.get(Revision, 1)
    if rev is None:
        s.add(Revision(id=1, value=1))
    else:
        rev.value += 1
        s.add(rev)


def current_revision(s: Session) -> int:
    rev = s.get(Revision, 1)
    return rev.value if rev else 0


# --- profile ----------------------------------------------------------------


def get_profile(s: Session) -> LearnerProfile:
    profile = s.get(LearnerProfile, 1)
    if profile is None:
        profile = LearnerProfile(id=1)
        s.add(profile)
        s.flush()
    return profile


def today(s: Session) -> date:
    """The learner's current date, in their time zone."""
    return datetime.now(ZoneInfo(get_profile(s).timezone)).date()


def update_profile(s: Session, changes: ProfileIn) -> LearnerProfile:
    profile = get_profile(s)
    for key, value in changes.model_dump(exclude_none=True).items():
        setattr(profile, key, value)
    profile.updated_at = utcnow()
    s.add(profile)
    return profile


def add_learning_note(s: Session, text: str) -> LearnerProfile:
    """Append one dated line under "Noticed by your agent" on the learner's How I learn page.
    What the learner wrote is never changed."""
    line = " ".join(clean_text(text).split())
    if not line:
        raise DomainError("Write the note: one short line about how the learner learns.")
    if len(line) > 300:
        raise DomainError("Keep the note to one short line (300 characters at most).")
    profile = get_profile(s)
    page = profile.how_i_learn.rstrip()
    if AGENT_NOTES_HEADING not in page:
        page = (page + "\n\n" if page else "") + AGENT_NOTES_HEADING
    page += f"\n- {today(s).isoformat()}: {line}"
    if len(page) > HOW_I_LEARN_MAX:
        raise DomainError(
            f"How I learn is full ({HOW_I_LEARN_MAX} characters). Ask the learner to tidy it in Settings first."
        )
    profile.how_i_learn = page
    profile.updated_at = utcnow()
    s.add(profile)
    return profile


# --- goals ------------------------------------------------------------------


def _unique_goal_slug(s: Session, title: str) -> str:
    base = slugify(title)
    slug, n = base, 2
    while s.exec(select(Goal).where(Goal.slug == slug)).first():
        slug, n = f"{base}-{n}", n + 1
    return slug


def create_goal(
    s: Session,
    title: str,
    description: str = "",
    target_date: date | None = None,
    hours_per_week: float | None = None,
) -> Goal:
    goal = Goal(
        title=title,
        slug=_unique_goal_slug(s, title),
        description=clean_text(description),
        target_date=target_date,
        hours_per_week=hours_per_week,
    )
    s.add(goal)
    s.flush()
    s.add(GoalVersion(goal_id=goal.id or 0, version=1, reason="Goal created as a draft", diff={}))
    return goal


def get_goal(s: Session, goal_id: int) -> Goal:
    goal = s.get(Goal, goal_id)
    if goal is None or goal.archived:
        raise DomainError(f"No goal with id {goal_id}.")
    return goal


def list_goals(s: Session) -> list[Goal]:
    return list(s.exec(select(Goal).where(col(Goal.archived).is_(False)).order_by(col(Goal.id))))


def pause_goal(s: Session, goal_id: int, paused: bool) -> Goal:
    """Pause an active goal (it keeps its roadmap, logs and notes but is not planned) or resume it."""
    goal = get_goal(s, goal_id)
    if goal.status != "active":
        raise DomainError(f"'{goal.title}' is a draft; only an active goal can be paused.")
    if paused == (goal.paused_at is not None):
        raise DomainError(f"'{goal.title}' is already {'paused' if paused else 'running'}.")
    goal.paused_at = utcnow() if paused else None
    s.add(goal)
    return goal


def check_not_paused(goal: Goal) -> None:
    if goal.paused_at is not None:
        raise DomainError(f"'{goal.title}' is paused. Resume it to plan days for it.")


def day_budget(s: Session, day: date | None = None, except_goal: int | None = None) -> dict[str, Any]:
    """The learner's daily hours shared by all goals: what other goals' plans already take that day."""
    day = day or today(s)
    per_day = get_profile(s).default_hours
    plans = s.exec(
        select(DailyPlan, Goal)
        .join(Goal, col(Goal.id) == col(DailyPlan.goal_id))
        .where(DailyPlan.day == day, col(Goal.archived).is_(False))
    ).all()
    others = [(p, g) for p, g in plans if g.id != except_goal]
    planned = round(sum(p.hours for p, _ in others), 2)
    return {
        "day": day.isoformat(),
        "hours_per_day": per_day,
        "planned_elsewhere": planned,
        "hours_left": round(max(per_day - planned, 0), 2),
        "other_plans": [{"goal_id": g.id, "title": g.title, "hours": p.hours} for p, g in others],
    }


def budget_warning(s: Session, goal_id: int, hours: float, day: date | None = None) -> str | None:
    """A note when this plan and the other goals' plans together go over the learner's daily hours."""
    budget = day_budget(s, day, except_goal=goal_id)
    total = budget["planned_elsewhere"] + hours
    if total > budget["hours_per_day"] + 0.01:
        return (
            f"With your other roadmaps' plans this day comes to {total:g} h; "
            f"your daily hours are {budget['hours_per_day']:g} h."
        )
    return None


def default_plan_hours(s: Session, goal_id: int, day: date | None = None) -> float:
    """What is left of the day's hours after other goals' plans, or the full day when nothing is left."""
    budget = day_budget(s, day, except_goal=goal_id)
    return budget["hours_left"] if budget["hours_left"] >= 0.25 else budget["hours_per_day"]


def _depth(t_in: TopicIn) -> dict[str, Any]:
    return {
        "description": t_in.description.strip(),
        "concepts": [c.strip() for c in t_in.concepts if c.strip()],
        "outcomes": [o.strip() for o in t_in.outcomes if o.strip()],
        "approach": t_in.approach.strip(),
    }


def _check_shape(modules: list[ModuleIn]) -> None:
    problems = roadmap_problems(modules)
    if problems:
        raise DomainError("; ".join(problems) + ".")


def _new_topic(s: Session, module_id: int, t_in: TopicIn, parent: Topic | None, position: int, slug: str) -> Topic:
    """Write one node and, for a section, its children in order."""
    topic = Topic(
        module_id=module_id,
        parent_id=parent.id if parent else None,
        kind="section" if t_in.is_section else "topic",
        title=t_in.title,
        slug=slug,
        position=position,
        est_hours=_leaf_hours(t_in) or 1.0,
        **_depth(t_in),
        source_refs=_source_refs(s, t_in),
    )
    s.add(topic)
    s.flush()
    taken: set[str] = set()
    for pos, sub in enumerate(t_in.subtopics):
        base = f"{topic.slug}--{slugify(sub.title)}"
        sub_slug, n = base, 2
        while sub_slug in taken:
            sub_slug, n = f"{base}-{n}", n + 1
        taken.add(sub_slug)
        _new_topic(s, module_id, sub, topic, pos, sub_slug)
    return topic


def _count_nodes(nodes: list[TopicIn]) -> int:
    return sum(1 + _count_nodes(n.subtopics) for n in nodes)


def _drop_deepest_first(s: Session, topics: list[Topic]) -> None:
    """Delete topics so that children go before the parents they point at."""
    by_id = {t.id: t for t in topics}

    def depth(t: Topic) -> int:
        d = 0
        while t.parent_id is not None and t.parent_id in by_id:
            t, d = by_id[t.parent_id], d + 1
        return d

    for t in sorted(topics, key=depth, reverse=True):
        s.delete(t)
        s.flush()


def set_goal_structure(s: Session, goal_id: int, modules: list[ModuleIn]) -> dict[str, Any]:
    """Replace a DRAFT goal's modules, sections and topics.

    Once a goal is active, changes must go through propose_goal_change and the learner's
    approval, so this refuses active goals.
    """
    goal = get_goal(s, goal_id)
    if goal.status != "draft":
        raise DomainError(
            "This goal is active. Changes to an active goal must be proposed and approved by the learner: "
            "use propose_goal_change."
        )
    _check_shape(modules)
    old_modules = s.exec(select(Module).where(Module.goal_id == goal_id)).all()
    for m in old_modules:
        _drop_deepest_first(s, list(s.exec(select(Topic).where(Topic.module_id == m.id)).all()))
        s.delete(m)
    s.flush()

    for m_pos, m_in in enumerate(modules):
        module = Module(
            goal_id=goal_id,
            title=m_in.title,
            slug=slugify(m_in.title),
            position=m_pos,
            guide_md=m_in.guide_md,
            milestone=m_in.milestone,
        )
        s.add(module)
        s.flush()
        taken: set[str] = set()
        for t_pos, t_in in enumerate(m_in.topics):
            base = slugify(t_in.title)
            slug, n = base, 2
            while slug in taken:
                slug, n = f"{base}-{n}", n + 1
            taken.add(slug)
            _new_topic(s, module.id or 0, t_in, None, t_pos, slug)
    s.flush()
    leaves = sum(1 for m in modules for _ in _leaves_in(m.topics))
    return {
        "modules": len(modules),
        "topics": leaves,
        "nodes": sum(_count_nodes(m.topics) for m in modules),
        "gaps": roadmap_gaps(modules),
    }


def _leaves_in(nodes: list[TopicIn]) -> Iterable[TopicIn]:
    for n in nodes:
        if n.is_section:
            yield from _leaves_in(n.subtopics)
        else:
            yield n


def stored_modules(s: Session, goal_id: int) -> list[ModuleIn]:
    """A goal's current roadmap in the shape set_goal_structure takes (removed topics left out)."""
    modules = s.exec(
        select(Module).where(Module.goal_id == goal_id, col(Module.removed).is_(False)).order_by(col(Module.position))
    ).all()
    topics = _live(_goal_topics(s, goal_id))

    def topic_in(t: Topic) -> TopicIn:
        children = [topic_in(c) for c in topics if c.parent_id == t.id]
        return TopicIn(
            kind="section" if t.kind == "section" else "topic",
            title=t.title,
            est_hours=t.est_hours if t.est_hours > 0 else 1.0,
            description=t.description,
            concepts=list(t.concepts),
            outcomes=list(t.outcomes),
            approach=t.approach,
            sources=[SourceRef.model_validate(r) for r in t.source_refs if r.get("resource_id") is not None],
            subtopics=children,
        )

    return [
        ModuleIn(
            title=m.title,
            guide_md=m.guide_md,
            milestone=m.milestone,
            topics=[topic_in(t) for t in topics if t.module_id == m.id and t.parent_id is None],
        )
        for m in modules
    ]


def stored_gaps(s: Session, goal_id: int) -> list[str]:
    return roadmap_gaps(stored_modules(s, goal_id))


def activate_goal(s: Session, goal_id: int) -> Goal:
    goal = get_goal(s, goal_id)
    if goal.status == "active":
        return goal
    has_topics = s.exec(select(func.count()).select_from(Topic).join(Module).where(Module.goal_id == goal_id)).one()
    if not has_topics:
        raise DomainError("Add modules and topics before activating the goal.")
    gaps = stored_gaps(s, goal_id)
    if gaps:
        shown = "; ".join(gaps[:12]) + (f"; and {len(gaps) - 12} more" if len(gaps) > 12 else "")
        raise DomainError(
            "The roadmap is not detailed enough to approve yet. Fix these with set_goal_structure, "
            f"show the learner, then activate: {shown}."
        )
    goal.status = "active"
    s.add(goal)
    s.add(GoalVersion(goal_id=goal_id, version=goal.version, reason="Roadmap approved by the learner", diff={}))
    return goal


def delete_goal(s: Session, goal_id: int) -> dict[str, Any]:
    """Delete a goal with everything that belongs to it: roadmap, versions, plans, logs and the mastery
    they recorded, proposals, coverage history and note sheet rows. Resources stay in the library,
    unlinked. The caller removes the notes folder (``notes.remove_goal_notes``)."""
    goal = get_goal(s, goal_id)
    module_ids = list(s.exec(select(Module.id).where(Module.goal_id == goal_id)).all())
    topics = list(s.exec(select(Topic).where(col(Topic.module_id).in_(module_ids))).all())
    topic_ids = [t.id for t in topics]
    plan_ids = list(s.exec(select(DailyPlan.id).where(DailyPlan.goal_id == goal_id)).all())
    log_ids = list(s.exec(select(LogEntry.id).where(LogEntry.goal_id == goal_id)).all())
    counts = {"modules": len(module_ids), "topics": len(topic_ids), "logs": len(log_ids), "plans": len(plan_ids)}

    def drop(rows: Iterable[Any]) -> int:
        n = 0
        for row in rows:
            s.delete(row)
            n += 1
        s.flush()
        return n

    from . import focus  # focus builds on services

    counts["focuses"] = focus.delete_for_goal(s, goal_id)
    from . import review  # review builds on services

    counts["reviews"] = review.delete_for_goal(s, goal_id)
    from . import quiz  # quiz builds on services

    counts["quizzes"] = quiz.delete_for_goal(s, topic_ids)
    counts["notes"] = drop(s.exec(select(NoteSheet).where(col(NoteSheet.topic_id).in_(topic_ids))).all())
    drop(s.exec(select(PlanBlock).where(col(PlanBlock.plan_id).in_(plan_ids))).all())
    drop(s.exec(select(PlanBlock).where(col(PlanBlock.topic_id).in_(topic_ids))).all())
    drop(s.exec(select(DailyPlan).where(DailyPlan.goal_id == goal_id)).all())
    drop(s.exec(select(MasteryEvent).where(col(MasteryEvent.topic_id).in_(topic_ids))).all())
    drop(s.exec(select(MasteryEvent).where(col(MasteryEvent.log_id).in_(log_ids))).all())
    drop(s.exec(select(ItemCheck).where(col(ItemCheck.topic_id).in_(topic_ids))).all())
    drop(s.exec(select(RevisionEvent).where(col(RevisionEvent.topic_id).in_(topic_ids))).all())
    drop(s.exec(select(LogEntry).where(LogEntry.goal_id == goal_id)).all())
    counts["proposals"] = drop(s.exec(select(Suggestion).where(Suggestion.goal_id == goal_id)).all())
    drop(s.exec(select(CoverageSnapshot).where(CoverageSnapshot.goal_id == goal_id)).all())
    drop(s.exec(select(GoalVersion).where(GoalVersion.goal_id == goal_id)).all())
    unlinked = 0
    for r in s.exec(select(Resource).where(Resource.goal_id == goal_id)).all():
        r.goal_id = None
        s.add(r)
        unlinked += 1
    counts["resources_unlinked"] = unlinked
    _drop_deepest_first(s, topics)
    drop(s.exec(select(Module).where(Module.goal_id == goal_id)).all())
    s.delete(goal)
    s.flush()
    return {"goal_id": goal_id, "title": goal.title, "slug": goal.slug, "deleted": counts}


# --- mastery & coverage -------------------------------------------------------


def current_mastery(s: Session, topic_ids: list[int], as_of: date | None = None) -> dict[int, Mastery]:
    """Latest mastery level per topic (0 when no events), optionally counting only events up to a day."""
    result = {tid: Mastery.NOT_STARTED for tid in topic_ids}
    if not topic_ids:
        return result
    query = select(MasteryEvent).where(col(MasteryEvent.topic_id).in_(topic_ids), col(MasteryEvent.voided_at).is_(None))
    if as_of is not None:
        query = query.where(MasteryEvent.day <= as_of)
    for ev in s.exec(query.order_by(col(MasteryEvent.id))).all():
        result[ev.topic_id] = Mastery(ev.level)
    return result


def _goal_topics(s: Session, goal_id: int) -> list[Topic]:
    query = select(Topic).join(Module).where(Module.goal_id == goal_id, col(Module.removed).is_(False))
    return list(s.exec(query.order_by(col(Module.position), col(Topic.position))).all())


def goal_coverage(s: Session, goal_id: int, as_of: date | None = None) -> coverage.Coverage:
    leaves = _leaf_topics(_goal_topics(s, goal_id))
    mastery = current_mastery(s, [t.id for t in leaves if t.id is not None], as_of)
    return coverage.compute(coverage.TopicState(t.est_hours, mastery[t.id or 0]) for t in leaves)


def today_summary(s: Session, goal_id: int, day: date | None = None) -> dict[str, Any]:
    """Coverage gained on a day (default: the learner's today) and hours logged that day."""
    day = day or today(s)
    gained = coverage.delta(goal_coverage(s, goal_id, day - timedelta(days=1)), goal_coverage(s, goal_id, day))
    logged = s.exec(select(LogEntry).where(LogEntry.goal_id == goal_id, LogEntry.day == day)).all()
    return {
        "day": day.isoformat(),
        "coverage_delta_pct": gained,
        "logs": len(logged),
        "hours_logged": round(sum(log.hours or 0 for log in logged), 2),
    }


def _live(topics: list[Topic]) -> list[Topic]:
    """Topics not removed, and not under a removed section at any depth (removal is soft: history stays)."""
    by_id = {t.id: t for t in topics}
    dead: dict[int | None, bool] = {}

    def is_dead(t: Topic) -> bool:
        if t.id not in dead:
            parent = by_id.get(t.parent_id) if t.parent_id is not None else None
            dead[t.id] = t.removed or (parent is not None and is_dead(parent))
        return dead[t.id]

    return [t for t in topics if not is_dead(t)]


def _leaf_topics(topics: list[Topic]) -> list[Topic]:
    """The atomic topics that carry weight (sections only group them)."""
    return [t for t in _live(topics) if t.kind != "section"]


def _descendant_leaves(t: Topic, topics: list[Topic]) -> list[Topic]:
    """The atomic topics under a node (the node itself when it is a topic). ``topics`` are live ones."""
    if t.kind != "section":
        return [t]
    out: list[Topic] = []
    for c in topics:
        if c.parent_id == t.id:
            out += _descendant_leaves(c, topics)
    return out


def goal_tree(s: Session, goal_id: int, detail: bool = False) -> dict[str, Any]:
    goal = get_goal(s, goal_id)
    modules = s.exec(
        select(Module).where(Module.goal_id == goal_id, col(Module.removed).is_(False)).order_by(col(Module.position))
    ).all()
    all_topics = _live(_goal_topics(s, goal_id))
    mastery = current_mastery(s, [t.id for t in all_topics if t.id is not None])
    notes = {n.topic_id for n in s.exec(select(NoteSheet)).all()}
    from . import focus  # focus builds on services

    leaf_ids = [t.id or 0 for t in all_topics if t.kind != "section"]
    in_focus = focus.open_items_by_topic(s, leaf_ids)
    finished_rounds = focus.rounds(s, leaf_ids)
    from . import checks  # checks builds on services

    item_state = checks.current(s, leaf_ids)
    from . import revision  # revision builds on services

    schedules = revision.topic_schedules(s, [t for t in all_topics if t.kind != "section"], today(s))
    ref_ids = {r.get("resource_id") for t in all_topics for r in t.source_refs}
    resources = {r.id: r for r in s.exec(select(Resource).where(col(Resource.id).in_(ref_ids))).all()}

    def node_dict(t: Topic) -> dict[str, Any]:
        children = [c for c in all_topics if c.parent_id == t.id]
        base = {"id": t.id, "kind": "section" if t.kind == "section" else "topic", "title": t.title}
        if t.kind == "section":
            leaves = _descendant_leaves(t, all_topics)
            cov = coverage.compute(coverage.TopicState(x.est_hours, mastery[x.id or 0]) for x in leaves)
            return {
                **base,
                "description": clean_text(t.description),
                "est_hours": round(sum(x.est_hours for x in leaves), 2),
                "topic_count": len(leaves),
                "coverage_pct": cov.pct,
                "children": [node_dict(c) for c in children],
            }
        depth = (
            {
                "description": clean_text(t.description),
                "concepts": [clean_text(c) for c in t.concepts],
                "outcomes": [clean_text(o) for o in t.outcomes],
                "approach": clean_text(t.approach),
                **checks.summary(t, item_state.get(t.id or 0, {})),
            }
            if detail
            else {}
        )
        done = checks.summary(t, item_state.get(t.id or 0, {}))
        return {
            **base,
            "est_hours": t.est_hours,
            **depth,
            "items": {
                "concepts": len(t.concepts),
                "concepts_done": len(done["concepts_done"]),
                "outcomes": len(t.outcomes),
                "outcomes_done": len(done["outcomes_done"]),
            },
            "mastery": int(mastery.get(t.id or 0, Mastery.NOT_STARTED)),
            "has_note": t.id in notes,
            "focus": in_focus.get(t.id or 0),
            "rounds": finished_rounds.get(t.id or 0, 0),
            "revision": _revision_brief(schedules.get(t.id or 0)),
            "sources": [
                {**ref, **_source_label(resources, ref)} for ref in t.source_refs if ref.get("resource_id") in resources
            ],
            "children": [],
        }

    out_modules = []
    for m in modules:
        m_topics = [t for t in all_topics if t.module_id == m.id]
        cov = coverage.compute(coverage.TopicState(t.est_hours, mastery[t.id or 0]) for t in _leaf_topics(m_topics))
        out_modules.append(
            {
                "id": m.id,
                "title": m.title,
                "milestone": clean_text(m.milestone),
                "target_date": m.target_date.isoformat() if m.target_date else None,
                **({"guide_md": clean_text(m.guide_md)} if detail else {}),
                "coverage_pct": cov.pct,
                "topics": [node_dict(t) for t in m_topics if t.parent_id is None],
            }
        )

    overall = coverage.compute(
        coverage.TopicState(t.est_hours, mastery[t.id or 0]) for t in _leaf_topics(list(all_topics))
    )
    return {
        "id": goal.id,
        "title": goal.title,
        "status": goal.status,
        "paused": goal.paused_at is not None,
        "version": goal.version,
        "target_date": goal.target_date.isoformat() if goal.target_date else None,
        "coverage_pct": overall.pct,
        "hours_covered": overall.hours_covered,
        "hours_total": overall.hours_total,
        "modules": out_modules,
        **(
            {
                "description": clean_text(goal.description),
                "hours_per_week": goal.hours_per_week,
                "max_topic_hours": max_topic_hours(),
                "gaps": stored_gaps(s, goal_id) if goal.status == "draft" else [],
            }
            if detail
            else {}
        ),
    }


def _revision_brief(sched: dict[str, Any] | None) -> dict[str, Any] | None:
    if sched is None:
        return None
    keys = ("due", "is_due", "overdue_days", "step", "steps", "last_revised")
    return {k: sched[k] for k in keys}


def tree_leaves(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The atomic topics in a goal_tree branch, in roadmap order."""
    out: list[dict[str, Any]] = []
    for n in nodes:
        if n["kind"] == "section":
            out += tree_leaves(n["children"])
        else:
            out.append(n)
    return out


def progress_snapshot(s: Session, goal_id: int) -> dict[str, Any]:
    tree = goal_tree(s, goal_id)
    leaves: list[dict[str, Any]] = []

    for m in tree["modules"]:
        leaves.extend(tree_leaves(m["topics"]))
    counts = {level.name.lower(): 0 for level in Mastery}
    for t in leaves:
        counts[Mastery(t["mastery"]).name.lower()] += 1
    return {
        "goal_id": goal_id,
        "title": tree["title"],
        "status": tree["status"],
        "paused": tree["paused"],
        "coverage_pct": tree["coverage_pct"],
        "hours_covered": tree["hours_covered"],
        "hours_total": tree["hours_total"],
        "topics_by_mastery": counts,
        "modules": [{"title": m["title"], "coverage_pct": m["coverage_pct"]} for m in tree["modules"]],
        "next_unstarted": [t["title"] for t in leaves if t["mastery"] == 0][:5],
        "today": today_summary(s, goal_id),
        "open_proposals": len(
            s.exec(
                select(Suggestion.id).where(
                    Suggestion.goal_id == goal_id, Suggestion.status == SuggestionStatus.PROPOSED
                )
            ).all()
        ),
    }


# --- logs -------------------------------------------------------------------


def _topic_paths(s: Session, goal_id: int) -> tuple[list[Topic], dict[int, str]]:
    """Atomic topics of a goal and a readable path for every node ("Module › Section › Topic")."""
    topics = _live(_goal_topics(s, goal_id))
    by_id = {t.id: t for t in topics}
    modules = {m.id: m.title for m in s.exec(select(Module).where(Module.goal_id == goal_id)).all()}
    paths: dict[int, str] = {}
    for t in topics:
        parts = [t.title]
        node = t
        while node.parent_id is not None and node.parent_id in by_id:
            node = by_id[node.parent_id]
            parts.append(node.title)
        parts.append(modules.get(t.module_id, ""))
        paths[t.id or 0] = " › ".join(p for p in reversed(parts) if p)
    return _leaf_topics(topics), paths


def submit_log(
    s: Session, goal_id: int, raw_text: str, hours: float | None = None, day: date | None = None
) -> dict[str, Any]:
    """Store the learner's log verbatim and return the topics the agent can match it against."""
    goal = get_goal(s, goal_id)
    if goal.status != "active":
        raise DomainError("Logs count toward active goals only. Approve and activate the roadmap first.")
    if not raw_text.strip():
        raise DomainError("The log is empty. Ask the learner what they did today.")
    if hours is not None and not 0 <= hours <= 24:
        raise DomainError("hours must be between 0 and 24.")
    learner_today = today(s)
    day = day or learner_today
    if day > learner_today:
        raise DomainError(f"{day.isoformat()} is in the future for the learner (today is {learner_today.isoformat()}).")
    log = LogEntry(goal_id=goal_id, day=day, hours=hours, raw_text=raw_text.strip())
    s.add(log)
    s.flush()
    leaves, paths = _topic_paths(s, goal_id)
    mastery = current_mastery(s, [t.id for t in leaves if t.id is not None])
    from . import checks  # checks builds on services

    item_state = checks.current(s, [t.id or 0 for t in leaves])
    plan = get_plan(s, goal_id, day)
    return {
        "log_id": log.id,
        "day": day.isoformat(),
        "plan_blocks": [
            {"title": b["title"], "topic_id": b["topic_id"], "status": b["status"], "deliverable": b["deliverable"]}
            for b in (plan["blocks"] if plan else [])
        ],
        "topics": [
            {
                "topic_id": t.id,
                "path": paths[t.id or 0],
                "description": t.description,
                "mastery": int(mastery[t.id or 0]),
                "open_concepts": checks.open_items(t, item_state[t.id or 0], "concept"),
                "open_outcomes": checks.open_items(t, item_state[t.id or 0], "outcome"),
            }
            for t in leaves
        ],
        "next_step": (
            "Match the log to these topics, then call record_log_matches. For each match, list the open "
            "concepts the log covers and the outcomes it shows (only those). Ask the learner about any match "
            f"below {CONFIRM_BELOW} confidence first. Pass an empty list if nothing in the log fits the goal."
        ),
    }


def _get_log(s: Session, log_id: int) -> LogEntry:
    log = s.get(LogEntry, log_id)
    if log is None:
        raise DomainError(f"No log with id {log_id}.")
    return log


def record_log_matches(s: Session, log_id: int, matches: list[MatchIn]) -> dict[str, Any]:
    """Apply the agent's topic matches for a log as mastery events, after checking every rule.

    Rules: topics must be leaves of the log's goal; one match per topic; matches below
    CONFIRM_BELOW confidence need learner confirmation; a log raises a topic at most one
    level unless the evidence is a project; logs never lower a level (such matches are
    skipped, not errors). Nothing is applied if any match breaks a rule.
    """
    log = _get_log(s, log_id)
    goal = get_goal(s, log.goal_id)
    leaves, paths = _topic_paths(s, goal.id or 0)
    leaf_ids = {t.id for t in leaves}
    by_id = {t.id or 0: t for t in leaves}
    mastery = current_mastery(s, [t for t in leaf_ids if t is not None])
    from . import checks  # checks builds on services

    item_state = checks.current(s, [m.topic_id for m in matches if m.topic_id in leaf_ids])
    items: dict[int, tuple[list[str], list[str]]] = {}

    problems: list[str] = []
    seen: set[int] = set()
    for m in matches:
        if m.topic_id not in leaf_ids:
            problems.append(f"topic {m.topic_id} is not a leaf topic of '{goal.title}'")
            continue
        if m.topic_id in seen:
            problems.append(f"topic {m.topic_id} is matched twice")
        seen.add(m.topic_id)
        if m.confidence < CONFIRM_BELOW and not m.learner_confirmed:
            problems.append(
                f"'{paths[m.topic_id]}' has confidence {m.confidence:.2f}: ask the learner, "
                "then resend with learner_confirmed=true or drop it"
            )
        current = mastery[m.topic_id]
        if m.level > current + 1 and m.evidence_kind != EvidenceKind.PROJECT:
            problems.append(
                f"'{paths[m.topic_id]}' is at level {int(current)}; a log can raise it to {int(current) + 1} at most "
                "(only project evidence may jump straight to applied)"
            )
        topic = by_id[m.topic_id]
        found_c, bad_c = checks.resolve(topic, "concept", m.concepts)
        found_o, bad_o = checks.resolve(topic, "outcome", m.outcomes)
        problems += bad_c + bad_o
        items[m.topic_id] = (found_c, found_o)
        if m.level >= int(Mastery.APPLIED) and m.level > current and not bad_o:
            problem = checks.applied_problem(topic, item_state[m.topic_id], found_o)
            if problem:
                problems.append(problem)
    if problems:
        raise DomainError("Nothing was recorded. Fix these and call again: " + "; ".join(problems) + ".")

    before = goal_coverage(s, goal.id or 0)
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    events: list[MasteryEvent] = []
    marked: list[dict[str, Any]] = []
    revised: list[dict[str, Any]] = []
    from . import revision  # revision builds on services

    for m in matches:
        current = mastery[m.topic_id]
        found_c, found_o = items[m.topic_id]
        rows = checks.add(s, by_id[m.topic_id], "concept", found_c, log_id=log.id, day=log.day, evidence=m.evidence)
        rows += checks.add(s, by_id[m.topic_id], "outcome", found_o, log_id=log.id, day=log.day, evidence=m.evidence)
        if rows:
            marked.append(
                {
                    "topic_id": m.topic_id,
                    "path": paths[m.topic_id],
                    "concepts": [clean_text(r.item) for r in rows if r.kind == "concept"],
                    "outcomes": [clean_text(r.item) for r in rows if r.kind == "outcome"],
                }
            )
        if m.level <= current:
            skipped.append({"topic_id": m.topic_id, "path": paths[m.topic_id], "reason": f"already at {int(current)}"})
            if current >= Mastery.INTRODUCED:  # going over a learned topic again is a revision
                revision.from_log(s, m.topic_id, log.id or 0, log.day, m.evidence)
                revised.append({"topic_id": m.topic_id, "path": paths[m.topic_id], "recall": "good"})
            continue
        events.append(
            MasteryEvent(
                topic_id=m.topic_id,
                log_id=log.id,
                day=log.day,
                level=Mastery(m.level),
                previous_level=current,
                confidence=m.confidence,
                evidence=m.evidence,
                evidence_kind=m.evidence_kind.value,
                learner_confirmed=m.learner_confirmed,
            )
        )
        s.add(events[-1])
        applied.append({"topic_id": m.topic_id, "path": paths[m.topic_id], "from": int(current), "to": m.level})
    s.flush()
    from . import focus  # focus builds on services

    focus.link_events(s, events)

    after = goal_coverage(s, goal.id or 0)
    if log.coverage_before is None:
        log.coverage_before = before.pct
    log.coverage_after = after.pct
    log.matched_at = utcnow()
    s.add(log)
    refresh_snapshots(s, goal.id or 0, since=log.day)
    after_state = checks.current(s, [m.topic_id for m in matches])
    still_open = [
        {
            "topic_id": m.topic_id,
            "path": paths[m.topic_id],
            "concepts": checks.open_items(by_id[m.topic_id], after_state[m.topic_id], "concept"),
            "outcomes": checks.open_items(by_id[m.topic_id], after_state[m.topic_id], "outcome"),
        }
        for m in matches
    ]
    return {
        "log_id": log.id,
        "applied": applied,
        "marked": marked,
        "still_open": [o for o in still_open if o["concepts"] or o["outcomes"]],
        "skipped": skipped,
        "revised": revised,
        "coverage_before": before.pct,
        "coverage_after": after.pct,
        "today": today_summary(s, goal.id or 0, log.day),
    }


def refresh_snapshots(s: Session, goal_id: int, since: date) -> None:
    """Write the day's coverage snapshot and recompute later ones (a backdated log changes them)."""
    goal = get_goal(s, goal_id)
    days = {since} | {
        snap.day
        for snap in s.exec(
            select(CoverageSnapshot).where(CoverageSnapshot.goal_id == goal_id, CoverageSnapshot.day > since)
        ).all()
    }
    for day in sorted(days):
        cov = goal_coverage(s, goal_id, day)
        snap = s.exec(
            select(CoverageSnapshot).where(CoverageSnapshot.goal_id == goal_id, CoverageSnapshot.day == day)
        ).first() or CoverageSnapshot(goal_id=goal_id, day=day, coverage_pct=0, hours_covered=0, goal_version=0)
        snap.coverage_pct, snap.hours_covered, snap.goal_version = cov.pct, cov.hours_covered, goal.version
        s.add(snap)


def _log_dict(s: Session, log: LogEntry, events: Iterable[MasteryEvent], titles: dict[int, str]) -> dict[str, Any]:
    return {
        "id": log.id,
        "goal_id": log.goal_id,
        "day": log.day.isoformat(),
        "hours": log.hours,
        "raw_text": log.raw_text,
        "created_at": log.created_at.isoformat(),
        "status": "matched" if log.matched_at else "waiting",
        "coverage_before": log.coverage_before,
        "coverage_after": log.coverage_after,
        "matches": [
            {
                "topic_id": ev.topic_id,
                "topic": titles.get(ev.topic_id, f"Topic {ev.topic_id}"),
                "from": int(ev.previous_level),
                "to": int(ev.level),
                "confidence": ev.confidence,
                "evidence": ev.evidence,
                "evidence_kind": ev.evidence_kind,
                "learner_confirmed": ev.learner_confirmed,
                "set_by": ev.set_by,
            }
            for ev in events
        ],
    }


def list_logs(s: Session, goal_id: int, limit: int = 30) -> list[dict[str, Any]]:
    """Logs of a goal, newest day first, with the mastery changes each one caused."""
    get_goal(s, goal_id)
    logs = s.exec(
        select(LogEntry)
        .where(LogEntry.goal_id == goal_id)
        .order_by(col(LogEntry.day).desc(), col(LogEntry.id).desc())
        .limit(max(1, min(limit, 200)))
    ).all()
    ids = [log.id for log in logs]
    events = s.exec(
        select(MasteryEvent)
        .where(col(MasteryEvent.log_id).in_(ids), col(MasteryEvent.voided_at).is_(None))
        .order_by(col(MasteryEvent.id))
    ).all()
    _, titles = _topic_paths(s, goal_id)
    return [_log_dict(s, log, [e for e in events if e.log_id == log.id], titles) for log in logs]


def get_log(s: Session, log_id: int) -> dict[str, Any]:
    log = _get_log(s, log_id)
    events = s.exec(
        select(MasteryEvent)
        .where(MasteryEvent.log_id == log_id, col(MasteryEvent.voided_at).is_(None))
        .order_by(col(MasteryEvent.id))
    ).all()
    _, titles = _topic_paths(s, log.goal_id)
    return _log_dict(s, log, events, titles)


def coverage_history(s: Session, goal_id: int, days: int = 90) -> list[dict[str, Any]]:
    """Daily coverage snapshots (days with logs), oldest first."""
    get_goal(s, goal_id)
    start = today(s) - timedelta(days=max(1, min(days, 3650)))
    rows = s.exec(
        select(CoverageSnapshot)
        .where(CoverageSnapshot.goal_id == goal_id, CoverageSnapshot.day >= start)
        .order_by(col(CoverageSnapshot.day))
    ).all()
    return [{"day": r.day.isoformat(), "coverage_pct": r.coverage_pct, "hours_covered": r.hours_covered} for r in rows]


# --- daily plans ------------------------------------------------------------


def plan_candidates(s: Session, goal_id: int, limit: int = 8) -> dict[str, Any]:
    """Topics worth planning next, ranked, with the context the agent needs to size a day.

    Ranking: gaps (unstarted topics that come before work already started in roadmap order, or
    prerequisites of started topics), then topics stuck at Introduced for STUCK_AFTER_DAYS or
    more, then topics due for revision (revision.py), then topics not yet applied in a module due
    within two weeks (dates.py), then the next unstarted topics in roadmap order, then topics in
    progress to deepen.
    """
    goal = get_goal(s, goal_id)
    if goal.status != "active":
        raise DomainError("Plans are for active goals. Approve and activate the roadmap first.")
    leaves, paths = _topic_paths(s, goal_id)
    ids = [t.id for t in leaves if t.id is not None]
    mastery = current_mastery(s, ids)
    learner_today = today(s)
    last_day: dict[int, date] = {}
    live_events = select(MasteryEvent).where(col(MasteryEvent.topic_id).in_(ids), col(MasteryEvent.voided_at).is_(None))
    for ev in s.exec(live_events).all():
        last_day[ev.topic_id] = max(last_day.get(ev.topic_id, ev.day), ev.day)

    started = [i for i, t in enumerate(leaves) if mastery[t.id or 0] > 0]
    frontier = max(started, default=-1)
    prereqs_of_started = {p for t in leaves if mastery[t.id or 0] > 0 for p in t.prerequisite_ids}

    def remaining(t: Topic) -> float:
        return round(t.est_hours * (1 - coverage.CREDIT[mastery[t.id or 0]]), 2)

    from . import revision  # revision builds on services

    schedules = revision.topic_schedules(s, leaves, learner_today)
    from . import dates  # dates builds on services

    due_modules = dates.modules_due_soon(s, goal_id)
    ranked: list[tuple[float, int, Topic, str]] = []
    for i, t in enumerate(leaves):
        level = mastery[t.id or 0]
        if level == Mastery.NOT_STARTED and (i < frontier or t.id in prereqs_of_started):
            ranked.append((0, i, t, "gap: comes before topics you have already started"))
        elif level == Mastery.INTRODUCED and (learner_today - last_day[t.id or 0]).days >= STUCK_AFTER_DAYS:
            days = (learner_today - last_day[t.id or 0]).days
            ranked.append((1, i, t, f"stuck: introduced {days} days ago and not practised since"))
        elif (sched := schedules.get(t.id or 0)) is not None and sched["is_due"]:
            when = f"{sched['overdue_days']} days ago" if sched["overdue_days"] else "today"
            step = f"step {sched['step']} of {sched['steps']}"
            ranked.append((2, i, t, f"revise: due {when} ({step}); plan a revise block"))
        elif level < Mastery.APPLIED and t.module_id in due_modules:
            title, days = due_modules[t.module_id]
            when = "overdue" if days < 0 else "today" if days == 0 else f"in {days} days"
            ranked.append((2.5, i, t, f"due: its module '{title}' is due {when}"))
        elif level == Mastery.NOT_STARTED:
            ranked.append((3, i, t, "next: the next unstarted topic in roadmap order"))
        elif level in (Mastery.INTRODUCED, Mastery.PRACTICED):
            ranked.append((4, i, t, f"deepen: at {level.name.lower()}, not applied yet"))
    ranked.sort(key=lambda r: (r[0], r[1]))
    from . import checks  # checks builds on services

    item_state = checks.current(s, [t.id or 0 for _, _, t, _ in ranked[: max(1, min(limit, 30))]])

    ref_ids = {r.get("resource_id") for _, _, t, _ in ranked for r in t.source_refs}
    resources = {r.id: r for r in s.exec(select(Resource).where(col(Resource.id).in_(ref_ids))).all()}
    profile = get_profile(s)
    week_ago = learner_today - timedelta(days=7)
    recent = s.exec(select(LogEntry).where(LogEntry.goal_id == goal_id, LogEntry.day > week_ago)).all()
    cov = goal_coverage(s, goal_id)
    hours_left = round(cov.hours_total - cov.hours_covered, 2)
    pace: dict[str, Any] = {"hours_left": hours_left, "target_date": None, "hours_per_day_needed": None}
    if goal.target_date:
        days_left = max((goal.target_date - learner_today).days, 1)
        pace.update(target_date=goal.target_date.isoformat(), hours_per_day_needed=round(hours_left / days_left, 2))
    existing = s.exec(select(DailyPlan).where(DailyPlan.goal_id == goal_id, DailyPlan.day == learner_today)).first()
    return {
        "goal_id": goal_id,
        "today": learner_today.isoformat(),
        "has_plan_today": existing is not None,
        "paused": goal.paused_at is not None,
        "day_budget": day_budget(s, learner_today, except_goal=goal_id),
        "defaults": {
            "hours": default_plan_hours(s, goal_id),
            "window": profile.preferred_window,
            "modes": profile.preferred_modes,
            "level": profile.level,
        },
        "last_7_days": {"logs": len(recent), "hours": round(sum(log.hours or 0 for log in recent), 2)},
        "pace": pace,
        "candidates": [
            {
                "topic_id": t.id,
                "path": paths[t.id or 0],
                "mastery": int(mastery[t.id or 0]),
                "hours_to_applied": remaining(t),
                "reason": reason,
                "revision": _revision_brief(schedules.get(t.id or 0)),
                "description": clean_text(t.description),
                "concepts": [clean_text(c) for c in t.concepts],
                "outcomes": [clean_text(o) for o in t.outcomes],
                **checks.summary(t, item_state.get(t.id or 0, {})),
                "approach": clean_text(t.approach),
                "sources": [
                    {**ref, **_source_label(resources, ref)}
                    for ref in t.source_refs
                    if ref.get("resource_id") in resources
                ],
            }
            for _, _, t, reason in ranked[: max(1, min(limit, 30))]
        ],
    }


def create_daily_plan(
    s: Session,
    goal_id: int,
    hours: float,
    blocks: list[BlockIn],
    mode: PlanMode = PlanMode.MIXED,
    window: str = "",
    level: str = "",
    summary: str = "",
    day: date | None = None,
    replace: bool = False,
) -> DailyPlan:
    """One plan per goal and day. Blocks must add up to the target hours within PLAN_TOLERANCE."""
    goal = get_goal(s, goal_id)
    if goal.status != "active":
        raise DomainError("Plans are for active goals. Approve and activate the roadmap first.")
    check_not_paused(goal)
    if not 0 < hours <= 16:
        raise DomainError("hours must be more than 0 and at most 16.")
    learner_today = today(s)
    day = day or learner_today
    if not learner_today <= day <= learner_today + timedelta(days=7):
        raise DomainError(f"Plan for today or up to a week ahead (today is {learner_today.isoformat()}).")
    if not blocks:
        raise DomainError("A plan needs at least one block.")

    problems: list[str] = []
    planned = sum(b.minutes for b in blocks)
    target = hours * 60
    if abs(planned - target) > target * PLAN_TOLERANCE:
        problems.append(
            f"blocks add up to {planned} min but the target is {target:g} min (allowed: "
            f"{target * (1 - PLAN_TOLERANCE):g}-{target * (1 + PLAN_TOLERANCE):g})"
        )
    goal_topic_ids = {t.id for t in _live(_goal_topics(s, goal_id))}
    for b in blocks:
        if b.topic_id is not None and b.topic_id not in goal_topic_ids:
            problems.append(f"topic {b.topic_id} is not part of '{goal.title}'")
        if b.minutes >= STEPS_FROM_MINUTES and len([x for x in b.steps if x]) < MIN_STEPS:
            problems.append(
                f"'{b.title}': give at least {MIN_STEPS} concrete steps (what to cover, read or build, in order)"
            )
        if b.mode in (PlanMode.LEARN, PlanMode.REVISE) and not b.sources:
            problems.append(f"'{b.title}': name what to study from in sources (chapter and pages, timestamps, a link)")
        for src in b.sources:
            if src.resource_id is not None:
                resource = s.get(Resource, src.resource_id)
                if resource is None:
                    problems.append(f"'{b.title}': resource {src.resource_id} does not exist")
                elif src.section is not None and not 0 <= src.section < len(resource.outline):
                    problems.append(f"'{b.title}': resource {src.resource_id} has no section {src.section}")
    if problems:
        raise DomainError("The plan was not saved: " + "; ".join(problems) + ".")

    plan = s.exec(select(DailyPlan).where(DailyPlan.goal_id == goal_id, DailyPlan.day == day)).first()
    if plan is not None:
        if not replace:
            raise DomainError(
                f"There is already a plan for {day.isoformat()}. Ask the learner whether to replace it, "
                "then call again with replace=true."
            )
        for old in s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id)).all():
            s.delete(old)
        s.flush()
    else:
        plan = DailyPlan(goal_id=goal_id, day=day, hours=hours)
    plan.hours, plan.mode, plan.window, plan.level = hours, mode, window, level
    plan.summary = clean_text(summary)
    plan.updated_at = utcnow()
    s.add(plan)
    s.flush()
    for pos, b in enumerate(blocks):
        s.add(
            PlanBlock(
                plan_id=plan.id or 0,
                topic_id=b.topic_id,
                position=pos,
                title=b.title,
                start=b.start,
                minutes=b.minutes,
                mode=b.mode,
                deliverable=b.deliverable,
                reason=b.reason,
                steps=[x for x in b.steps if x],
                sources=[src.model_dump(exclude_defaults=True) | {"title": src.title} for src in b.sources],
            )
        )
    s.flush()
    return plan


def _block_source(resources: dict[int | None, Resource], src: dict[str, Any]) -> dict[str, Any]:
    """A block source with the cited resource's title and section label filled in, when it has one."""
    if src.get("resource_id") in resources:
        return {**_source_label(resources, src), **src}  # the agent's own title and note win
    return src


def plan_dict(s: Session, plan: DailyPlan) -> dict[str, Any]:
    blocks = s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id).order_by(col(PlanBlock.position))).all()
    ref_ids = {src.get("resource_id") for b in blocks for src in b.sources if src.get("resource_id") is not None}
    resources = {r.id: r for r in s.exec(select(Resource).where(col(Resource.id).in_(ref_ids))).all()}
    _, paths = _topic_paths(s, plan.goal_id)
    mastery = current_mastery(s, [b.topic_id for b in blocks if b.topic_id is not None])
    done = sum(b.minutes for b in blocks if b.status == BlockStatus.DONE)
    return {
        "id": plan.id,
        "goal_id": plan.goal_id,
        "day": plan.day.isoformat(),
        "hours": plan.hours,
        "mode": plan.mode.value if isinstance(plan.mode, PlanMode) else plan.mode,
        "window": plan.window,
        "level": plan.level,
        "summary": plan.summary,
        "updated_at": plan.updated_at.isoformat(),
        "minutes_planned": sum(b.minutes for b in blocks),
        "minutes_done": done,
        "blocks": [
            {
                "id": b.id,
                "title": b.title,
                "start": b.start,
                "minutes": b.minutes,
                "mode": b.mode.value if isinstance(b.mode, PlanMode) else b.mode,
                "topic_id": b.topic_id,
                "topic": paths.get(b.topic_id) if b.topic_id is not None else None,
                "mastery": int(mastery[b.topic_id]) if b.topic_id is not None else None,
                "deliverable": b.deliverable,
                "reason": b.reason,
                "steps": b.steps,
                "sources": [_block_source(resources, src) for src in b.sources],
                "status": b.status,
                "note": b.note,
            }
            for b in blocks
        ],
    }


def get_plan(s: Session, goal_id: int, day: date | None = None) -> dict[str, Any] | None:
    get_goal(s, goal_id)
    day = day or today(s)
    plan = s.exec(select(DailyPlan).where(DailyPlan.goal_id == goal_id, DailyPlan.day == day)).first()
    return plan_dict(s, plan) if plan else None


def update_plan_block(s: Session, block_id: int, status: BlockStatus, note: str | None = None) -> PlanBlock:
    """Tick, skip or reopen a block. Ticking never changes mastery: only logs do."""
    block = s.get(PlanBlock, block_id)
    if block is None:
        raise DomainError(f"No plan block with id {block_id}.")
    block.status = status.value
    block.completed_at = utcnow() if status == BlockStatus.DONE else None
    if note is not None:
        block.note = note
    s.add(block)
    plan = s.get(DailyPlan, block.plan_id)
    if plan is not None:
        plan.updated_at = utcnow()
        s.add(plan)
    return block


# --- proposals (propose-approve) -----------------------------------------------

MAX_OPEN_PROPOSALS = 3


class AddModuleOp(ModuleIn):
    """A new module with its sections and topics."""

    op: Literal["add_module"]
    after_module_id: int | None = Field(default=None, description="Place after this module; default: at the end.")


class AddTopicOp(BaseModel):
    op: Literal["add_topic"]
    module_id: int
    topic: TopicIn
    parent_topic_id: int | None = Field(
        default=None,
        validation_alias=AliasChoices("parent_topic_id", "section_id"),
        description="The section (or subsection) to add it to (also accepted as 'section_id'); "
        "default: directly in the module.",
    )
    after_topic_id: int | None = Field(default=None, description="Place after this sibling; default: at the end.")


class AddSectionOp(BaseModel):
    op: Literal["add_section"]
    module_id: int
    section: SectionIn
    parent_section_id: int | None = Field(
        default=None, description="Add as a subsection of this top-level section; default: directly in the module."
    )
    after_id: int | None = Field(default=None, description="Place after this sibling; default: at the end.")

    def as_add_topic(self) -> AddTopicOp:
        return AddTopicOp(
            op="add_topic",
            module_id=self.module_id,
            topic=self.section.as_node(),
            parent_topic_id=self.parent_section_id,
            after_topic_id=self.after_id,
        )


class EditTopicOp(BaseModel):
    op: Literal["edit_topic"]
    topic_id: int
    title: Text | None = Field(default=None, min_length=1)
    description: Text | None = None
    est_hours: float | None = Field(default=None, gt=0)
    concepts: list[Text] | None = Field(default=None, description="Replaces the topic's concepts.")
    outcomes: list[Text] | None = Field(default=None, description="Replaces the topic's outcomes.")
    approach: Text | None = Field(default=None, description="Replaces how to proceed.")
    sources: list[SourceRef] | None = Field(
        default=None, description="Replaces the topic's sources (ingested resources and sections)."
    )

    @model_validator(mode="after")
    def _something(self) -> "EditTopicOp":
        fields = (
            self.title,
            self.description,
            self.est_hours,
            self.concepts,
            self.outcomes,
            self.approach,
            self.sources,
        )
        if all(f is None for f in fields):
            raise ValueError(
                "edit_topic needs at least one of title, description, est_hours, concepts, outcomes, approach, sources"
            )
        return self


class RemoveTopicOp(BaseModel):
    op: Literal["remove_topic"]
    topic_id: int


class SetTargetDateOp(BaseModel):
    """Move the goal's target date (a re-plan). Use the date get_replan_options suggests."""

    op: Literal["set_target_date"]
    target_date: date | None = Field(default=None, description="The new target date; leave it out to drop the date.")


ChangeOp = Annotated[
    AddModuleOp | AddTopicOp | AddSectionOp | EditTopicOp | RemoveTopicOp | SetTargetDateOp,
    Field(discriminator="op"),
]


def _norm(title: str) -> str:
    return " ".join(title.lower().split())


class _Node:
    __slots__ = ("id", "parent", "module", "title", "weight", "mastery", "removed", "kind")

    def __init__(
        self, id: int, parent: int | None, module: int, title: str, weight: float, mastery: Mastery, kind: str
    ) -> None:
        self.id, self.parent, self.module, self.title = id, parent, module, title
        self.weight, self.mastery, self.removed, self.kind = weight, mastery, False, kind


def _simulate(s: Session, goal: Goal, ops: list[ChangeOp]) -> dict[str, Any]:
    """Check every op against the goal as it is now and work out the coverage impact, without writing.

    Raises DomainError listing every problem. Returns readable lines and coverage before/after.
    """
    topics = _live(_goal_topics(s, goal.id or 0))
    modules = {
        m.id: m.title
        for m in s.exec(select(Module).where(Module.goal_id == goal.id, col(Module.removed).is_(False))).all()
    }
    mastery = current_mastery(s, [t.id for t in topics if t.id is not None])
    nodes = {
        t.id or 0: _Node(t.id or 0, t.parent_id, t.module_id, t.title, t.est_hours, mastery[t.id or 0], t.kind)
        for t in topics
    }
    next_id = -1
    problems: list[str] = []
    lines: list[str] = []

    def new_node(parent: int | None, module: int, t_in: TopicIn) -> None:
        nonlocal next_id
        kind = "section" if t_in.is_section else "topic"
        node = _Node(next_id, parent, module, t_in.title, t_in.est_hours, Mastery.NOT_STARTED, kind)
        nodes[next_id] = node
        next_id -= 1
        for sub in t_in.subtopics:
            new_node(node.id, module, sub)

    def depth_of(node: _Node) -> int:
        d = 1
        while node.parent is not None and node.parent in nodes:
            node, d = nodes[node.parent], d + 1
        return d

    def is_live(node: _Node) -> bool:
        while True:
            if node.removed:
                return False
            if node.parent is None or node.parent not in nodes:
                return True
            node = nodes[node.parent]

    def live_topic(topic_id: int, n: int) -> _Node | None:
        node = nodes.get(topic_id)
        if node is None or not is_live(node) or topic_id < 0:
            problems.append(f"change {n}: topic {topic_id} is not a current topic or section of '{goal.title}'")
            return None
        return node

    target = goal.target_date
    for n, raw in enumerate(ops, start=1):
        op = raw.as_add_topic() if isinstance(raw, AddSectionOp) else raw
        if isinstance(op, SetTargetDateOp):
            new = op.target_date
            if new is not None and new <= today(s):
                problems.append(f"change {n}: the new target date {new.isoformat()} is not in the future")
                continue
            old = target.isoformat() if target else "none"
            lines.append(f"Move the target date from {old} to {new.isoformat() if new else 'none'}")
            target = new
            continue
        adds_section = isinstance(raw, AddSectionOp) or (isinstance(op, AddTopicOp) and op.topic.is_section)
        noun = "section" if adds_section else "topic"
        if isinstance(op, AddModuleOp):
            for gap in roadmap_gaps([op]) + roadmap_problems([op]):
                problems.append(f"change {n}: {gap}")
            if op.after_module_id is not None and op.after_module_id not in modules:
                problems.append(f"change {n}: module {op.after_module_id} is not part of '{goal.title}'")
            module_key = next_id
            next_id -= 1
            for t_in in op.topics:
                new_node(None, module_key, t_in)
            hours_added = sum(_leaf_hours(t) for t in op.topics)
            n_topics = sum(1 for _ in _leaves_in(op.topics))
            lines.append(f"Add module '{op.title}' with {n_topics} topics ({hours_added:g} h)")
        elif isinstance(op, AddTopicOp):
            for gap in topic_gaps(op.topic, op.topic.title):
                problems.append(f"change {n}: {gap}")
            if op.module_id not in modules:
                problems.append(f"change {n}: module {op.module_id} is not part of '{goal.title}'")
                continue
            parent = None
            depth = 1
            if op.parent_topic_id is not None:
                parent = live_topic(op.parent_topic_id, n)
                if parent is None:
                    continue
                if parent.kind != "section" or parent.module != op.module_id:
                    problems.append(
                        f"change {n}: '{parent.title}' is not a section of that module; topics are atomic, "
                        "so add beside it or inside a section"
                    )
                    continue
                depth = depth_of(parent) + 1
            for problem in nesting_problems(op.topic, op.topic.title, depth):
                problems.append(f"change {n}: {problem}")
            if op.after_topic_id is not None:
                after = live_topic(op.after_topic_id, n)
                if after is not None and (after.module != op.module_id or after.parent != op.parent_topic_id):
                    problems.append(f"change {n}: the 'after' item must be a sibling in the same place")
            new_node(op.parent_topic_id, op.module_id, op.topic)
            hours = _leaf_hours(op.topic)
            where = f"to '{parent.title}'" if parent else f"to '{modules[op.module_id]}'"
            lines.append(f"Add {noun} '{op.topic.title}' {where} ({hours:g} h)")
        elif isinstance(op, EditTopicOp):
            node = live_topic(op.topic_id, n)
            if node is None:
                continue
            if node.kind == "section" and any(
                f is not None for f in (op.est_hours, op.concepts, op.outcomes, op.approach, op.sources)
            ):
                problems.append(f"change {n}: '{node.title}' is a section: only its title and description can change")
                continue
            parts = []
            if op.title is not None and op.title != node.title:
                parts.append(f"rename to '{op.title}'")
            if op.est_hours is not None and op.est_hours != node.weight:
                if op.est_hours > max_topic_hours():
                    problems.append(
                        f"change {n}: {op.est_hours:g} h is too big for one topic (at most {max_topic_hours():g} h)"
                    )
                parts.append(f"estimate {node.weight:g} h → {op.est_hours:g} h")
                node.weight = op.est_hours
            if op.description is not None:
                parts.append("new description")
            if op.concepts is not None:
                parts.append(f"{len(op.concepts)} concepts")
            if op.outcomes is not None:
                parts.append(f"{len(op.outcomes)} outcomes")
            if op.approach is not None:
                parts.append("new way to proceed")
            if op.sources is not None:
                for ref in op.sources:
                    resource = s.get(Resource, ref.resource_id)
                    if resource is None:
                        problems.append(f"change {n}: resource {ref.resource_id} does not exist; ingest it first")
                    elif ref.section is not None and not 0 <= ref.section < len(resource.outline):
                        problems.append(f"change {n}: resource {ref.resource_id} has no section {ref.section}")
                titles = {
                    r.title
                    for r in s.exec(select(Resource).where(col(Resource.id).in_([x.resource_id for x in op.sources])))
                }
                parts.append(f"sources: {', '.join(sorted(titles)) or 'none'}")
            lines.append(f"Edit '{node.title}': {', '.join(parts) or 'no visible change'}")
            if op.title is not None:
                node.title = op.title
        else:
            node = live_topic(op.topic_id, n)
            if node is None:
                continue
            under = [x for x in nodes.values() if x.kind == "topic" and x.id != node.id and is_live(x)]
            node.removed = True
            gone = [x for x in under if not is_live(x)]
            if node.kind == "section":
                hours = sum(x.weight for x in gone)
                lines.append(f"Remove section '{node.title}' and its {len(gone)} topics ({hours:g} h; history is kept)")
            else:
                level = f", was {node.mastery.name.lower().replace('_', ' ')}" if node.mastery else ""
                lines.append(f"Remove '{node.title}' ({node.weight:g} h{level}; history is kept)")

    leaves = [x for x in nodes.values() if x.kind == "topic" and is_live(x)]
    if not leaves:
        problems.append("the goal would have no topics left")
    if problems:
        raise DomainError("Nothing was proposed: " + "; ".join(problems) + ".")

    before = goal_coverage(s, goal.id or 0)
    after = coverage.compute(coverage.TopicState(x.weight, x.mastery) for x in leaves)
    return {
        "lines": lines,
        "coverage_before": before.pct,
        "coverage_after": after.pct,
        "hours_total_before": before.hours_total,
        "hours_total_after": after.hours_total,
    }


def propose_goal_change(
    s: Session,
    goal_id: int,
    title: str,
    reason: str,
    kind: SuggestionType,
    ops: list[ChangeOp],
    source: str = "",
    learner_requested: bool = False,
) -> Suggestion:
    goal = get_goal(s, goal_id)
    if goal.status != "active":
        raise DomainError("This goal is a draft: change it directly with set_goal_structure.")
    if not ops:
        raise DomainError("A proposal needs at least one change.")
    open_props = s.exec(
        select(Suggestion).where(Suggestion.goal_id == goal_id, Suggestion.status == SuggestionStatus.PROPOSED)
    ).all()
    if any(_norm(p.title) == _norm(title) for p in open_props):
        raise DomainError(f"A proposal titled '{title}' is already waiting for the learner.")
    if len(open_props) >= MAX_OPEN_PROPOSALS:
        raise DomainError(
            f"{MAX_OPEN_PROPOSALS} proposals are already waiting. Ask the learner to approve or reject them first."
        )
    if not learner_requested:
        rejected = next(
            (
                p
                for p in s.exec(
                    select(Suggestion).where(
                        Suggestion.goal_id == goal_id, Suggestion.status == SuggestionStatus.REJECTED
                    )
                ).all()
                if _norm(p.title) == _norm(title)
            ),
            None,
        )
        if rejected is not None:
            note = f" ('{rejected.decision_note}')" if rejected.decision_note else ""
            raise DomainError(
                f"The learner rejected '{rejected.title}' before{note}. Do not propose it again unless they ask; "
                "if they asked, pass learner_requested=true."
            )
    impact = _simulate(s, goal, ops)
    proposal = Suggestion(
        goal_id=goal_id,
        type=kind,
        title=title,
        reason=clean_text(reason),
        change={"ops": [op.model_dump(mode="json", exclude_none=True) for op in ops]},
        impact=impact,
        source="learner asked" if learner_requested and not source else source,
    )
    s.add(proposal)
    s.flush()
    return proposal


def _ops_of(proposal: Suggestion) -> list[ChangeOp]:
    from pydantic import TypeAdapter

    return TypeAdapter(list[ChangeOp]).validate_python(proposal.change.get("ops", []))


def _unique_topic_slug(s: Session, module_id: int, base: str) -> str:
    taken = {t.slug for t in s.exec(select(Topic).where(Topic.module_id == module_id)).all()}
    slug, n = base, 2
    while slug in taken:
        slug, n = f"{base}-{n}", n + 1
    return slug


def _insert_topic(s: Session, module_id: int, t_in: TopicIn, parent: Topic | None, after_id: int | None) -> Topic:
    siblings = list(
        s.exec(
            select(Topic)
            .where(Topic.module_id == module_id, Topic.parent_id == (parent.id if parent else None))
            .order_by(col(Topic.position))
        ).all()
    )
    after = next((x for x in siblings if x.id == after_id), None)
    position = after.position + 1 if after else (max((x.position for x in siblings), default=-1) + 1)
    for x in siblings:
        if x.position >= position:
            x.position += 1
            s.add(x)
    base = f"{parent.slug}--{slugify(t_in.title)}" if parent else slugify(t_in.title)
    if parent is not None and parent.kind != "section":
        parent.kind = "section"  # older data: a node that gains children groups them
        s.add(parent)
    return _new_topic(s, module_id, t_in, parent, position, _unique_topic_slug(s, module_id, base))


def _apply(s: Session, goal: Goal, ops: list[ChangeOp]) -> None:
    for raw in ops:
        op = raw.as_add_topic() if isinstance(raw, AddSectionOp) else raw
        if isinstance(op, SetTargetDateOp):
            goal.target_date = op.target_date
            s.add(goal)
        elif isinstance(op, AddModuleOp):
            modules = list(s.exec(select(Module).where(Module.goal_id == goal.id).order_by(col(Module.position))).all())
            after = next((m for m in modules if m.id == op.after_module_id), None)
            position = after.position + 1 if after else len(modules)
            for m in modules:
                if m.position >= position:
                    m.position += 1
                    s.add(m)
            taken = {m.slug for m in modules}
            slug, n = slugify(op.title), 2
            while slug in taken:
                slug, n = f"{slugify(op.title)}-{n}", n + 1
            module = Module(
                goal_id=goal.id or 0,
                title=op.title,
                slug=slug,
                position=position,
                guide_md=op.guide_md,
                milestone=op.milestone,
            )
            s.add(module)
            s.flush()
            for t_in in op.topics:
                _insert_topic(s, module.id or 0, t_in, None, None)
        elif isinstance(op, AddTopicOp):
            parent = s.get(Topic, op.parent_topic_id) if op.parent_topic_id is not None else None
            _insert_topic(s, op.module_id, op.topic, parent, op.after_topic_id)
        elif isinstance(op, EditTopicOp):
            topic = s.get(Topic, op.topic_id)
            assert topic is not None
            if op.title is not None:
                topic.title = op.title  # the slug (and note path) stays stable
            if op.description is not None:
                topic.description = op.description
            if op.est_hours is not None:
                topic.est_hours = op.est_hours
            if op.concepts is not None:
                topic.concepts = [c.strip() for c in op.concepts if c.strip()]
            if op.outcomes is not None:
                topic.outcomes = [o.strip() for o in op.outcomes if o.strip()]
            if op.approach is not None:
                topic.approach = op.approach.strip()
            if op.sources is not None:
                topic.source_refs = [
                    ref.model_dump(exclude_defaults=True) | {"resource_id": ref.resource_id} for ref in op.sources
                ]
            s.add(topic)
        else:
            topic = s.get(Topic, op.topic_id)
            assert topic is not None
            topic.removed = True
            s.add(topic)
    s.flush()


def _get_proposal(s: Session, proposal_id: int) -> Suggestion:
    proposal = s.get(Suggestion, proposal_id)
    if proposal is None:
        raise DomainError(f"No proposal with id {proposal_id}.")
    return proposal


def resolve_proposal(s: Session, proposal_id: int, approve: bool, note: str = "") -> Suggestion:
    """Approve (apply as a new goal version) or reject a waiting proposal. Only the learner decides."""
    proposal = _get_proposal(s, proposal_id)
    if proposal.status != SuggestionStatus.PROPOSED:
        raise DomainError(f"Proposal {proposal_id} was already {proposal.status.value}.")
    goal = get_goal(s, proposal.goal_id)
    proposal.decision_note = note
    proposal.resolved_at = utcnow()
    if not approve:
        proposal.status = SuggestionStatus.REJECTED
        s.add(proposal)
        return proposal

    ops = _ops_of(proposal)
    try:
        impact = _simulate(s, goal, ops)  # the roadmap may have changed since it was proposed
    except DomainError as exc:
        raise DomainError(
            f"This proposal no longer fits the roadmap ({exc}). Reject it and propose a fresh one."
        ) from exc
    _apply(s, goal, ops)
    goal.version += 1
    s.add(goal)
    s.add(
        GoalVersion(
            goal_id=goal.id or 0,
            version=goal.version,
            reason=f"Approved: {proposal.title}",
            diff={"proposal_id": proposal.id, "ops": proposal.change.get("ops", []), **impact},
        )
    )
    proposal.status = SuggestionStatus.APPROVED
    proposal.goal_version = goal.version
    proposal.impact = impact
    s.add(proposal)
    s.flush()
    refresh_snapshots(s, goal.id or 0, since=today(s))
    return proposal


def proposal_dict(p: Suggestion) -> dict[str, Any]:
    return {
        "id": p.id,
        "goal_id": p.goal_id,
        "kind": p.type.value,
        "title": p.title,
        "reason": p.reason,
        "source": p.source,
        "status": p.status.value,
        "changes": p.impact.get("lines", []),
        "ops": p.change.get("ops", []),
        "coverage_before": p.impact.get("coverage_before"),
        "coverage_after": p.impact.get("coverage_after"),
        "hours_total_before": p.impact.get("hours_total_before"),
        "hours_total_after": p.impact.get("hours_total_after"),
        "decision_note": p.decision_note,
        "goal_version": p.goal_version,
        "created_at": p.created_at.isoformat(),
        "resolved_at": p.resolved_at.isoformat() if p.resolved_at else None,
    }


def list_proposals(
    s: Session, goal_id: int | None = None, status: SuggestionStatus | None = None, limit: int = 50
) -> list[dict[str, Any]]:
    query = select(Suggestion)
    if goal_id is not None:
        get_goal(s, goal_id)
        query = query.where(Suggestion.goal_id == goal_id)
    if status is not None:
        query = query.where(Suggestion.status == status)
    rows = s.exec(query.order_by(col(Suggestion.id).desc()).limit(max(1, min(limit, 200)))).all()
    return [proposal_dict(p) for p in rows]


def goal_history(s: Session, goal_id: int) -> list[dict[str, Any]]:
    get_goal(s, goal_id)
    rows = s.exec(select(GoalVersion).where(GoalVersion.goal_id == goal_id).order_by(col(GoalVersion.id).desc())).all()
    return [
        {
            "version": v.version,
            "reason": v.reason,
            "changes": v.diff.get("lines", []),
            "coverage_before": v.diff.get("coverage_before"),
            "coverage_after": v.diff.get("coverage_after"),
            "created_at": v.created_at.isoformat(),
        }
        for v in rows
    ]


# --- resources ----------------------------------------------------------------

CHUNK_CHARS = 2000


def _source_refs(s: Session, t_in: TopicIn) -> list[dict[str, Any]]:
    refs = []
    for ref in t_in.sources:
        resource = s.get(Resource, ref.resource_id)
        if resource is None:
            raise DomainError(f"Topic '{t_in.title}' cites resource {ref.resource_id}, which does not exist.")
        if ref.section is not None and not 0 <= ref.section < len(resource.outline):
            raise DomainError(f"Resource {ref.resource_id} has no section {ref.section} (see its outline).")
        refs.append(ref.model_dump(exclude_defaults=True) | {"resource_id": ref.resource_id})
    return refs


def _source_label(resources: dict[int | None, Resource], ref: dict[str, Any]) -> dict[str, Any]:
    r = resources[ref["resource_id"]]
    section = r.outline[ref["section"]] if ref.get("section") is not None and ref["section"] < len(r.outline) else None
    return {
        "title": r.title,
        "kind": r.kind,
        "location": r.location,
        "section_title": section["title"] if section else None,
        "ref": section["ref"] if section else None,
    }


def _split(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Split text into pieces of at most `limit` characters, on paragraph then line then word boundaries."""
    pieces: list[str] = []
    current = ""
    for para in [p.strip() for p in text.split("\n\n") if p.strip()]:
        while len(para) > limit:
            cut = para.rfind("\n", 0, limit)
            cut = cut if cut > limit // 2 else para.rfind(" ", 0, limit)
            cut = cut if cut > limit // 2 else limit
            if current:
                pieces.append(current)
                current = ""
            pieces.append(para[:cut].strip())
            para = para[cut:].strip()
        if current and len(current) + len(para) + 2 > limit:
            pieces.append(current)
            current = ""
        current = f"{current}\n\n{para}" if current else para
    if current:
        pieces.append(current)
    return pieces


def store_resource(
    s: Session, extracted: Any, location: str = "", goal_id: int | None = None, title: str = ""
) -> Resource:
    """Save extracted sections as an ingested resource with searchable chunks.

    Re-ingesting the same location replaces the earlier copy's text (same resource id).
    """
    if goal_id is not None:
        get_goal(s, goal_id)
    resource = s.exec(select(Resource).where(Resource.location == location)).first() if location else None
    if resource is None:
        resource = Resource(kind=extracted.kind)
    else:
        for old in s.exec(select(ResourceChunk).where(ResourceChunk.resource_id == resource.id)).all():
            s.delete(old)
    resource.kind = extracted.kind
    resource.title = title or extracted.title
    resource.location = location
    resource.goal_id = goal_id if goal_id is not None else resource.goal_id
    resource.status, resource.error = "ingested", ""
    s.add(resource)
    s.flush()

    outline: list[dict[str, Any]] = []
    position = 0
    words = 0
    for index, section in enumerate(extracted.sections):
        pieces = _split(section.text) or [""]
        section_words = len(section.text.split())
        words += section_words
        outline.append(
            {
                "index": index,
                "title": section.title,
                "level": section.level,
                "ref": section.ref,
                "chunk": position,
                "words": section_words,
            }
        )
        for piece in pieces:
            if piece:
                s.add(
                    ResourceChunk(
                        resource_id=resource.id or 0,
                        position=position,
                        section=index,
                        heading=section.title,
                        text=piece,
                    )
                )
                position += 1
    resource.outline, resource.words = outline, words
    s.add(resource)
    s.flush()
    return resource


def resource_dict(r: Resource, with_outline: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": r.id,
        "goal_id": r.goal_id,
        "kind": r.kind,
        "title": r.title,
        "location": r.location,
        "status": r.status,
        "words": r.words,
        "sections": len(r.outline),
        "created_at": r.created_at.isoformat(),
    }
    if with_outline:
        out["outline"] = [{k: sec[k] for k in ("index", "title", "level", "ref", "words")} for sec in r.outline]
    return out


def get_resource(s: Session, resource_id: int) -> Resource:
    resource = s.get(Resource, resource_id)
    if resource is None:
        raise DomainError(f"No resource with id {resource_id}.")
    return resource


def list_resources(s: Session, goal_id: int | None = None) -> list[dict[str, Any]]:
    query = select(Resource)
    if goal_id is not None:
        get_goal(s, goal_id)
        query = query.where(Resource.goal_id == goal_id)
    return [resource_dict(r) for r in s.exec(query.order_by(col(Resource.id).desc())).all()]


def read_resource(
    s: Session, resource_id: int, section: int | None = None, from_chunk: int | None = None, max_chars: int = 8000
) -> dict[str, Any]:
    """Text of a resource, from a section (outline index) or chunk position, up to max_chars. Page with next_chunk."""
    resource = get_resource(s, resource_id)
    max_chars = max(500, min(max_chars, 40000))
    start = 0
    if section is not None:
        if not 0 <= section < len(resource.outline):
            raise DomainError(f"Resource {resource_id} has sections 0-{len(resource.outline) - 1}.")
        start = resource.outline[section]["chunk"]
    elif from_chunk is not None:
        start = max(0, from_chunk)
    chunks = s.exec(
        select(ResourceChunk)
        .where(ResourceChunk.resource_id == resource_id, ResourceChunk.position >= start)
        .order_by(col(ResourceChunk.position))
    ).all()
    parts: list[str] = []
    used, last_section, next_chunk = 0, -1, None
    for chunk in chunks:
        if parts and used + len(chunk.text) > max_chars:
            next_chunk = chunk.position
            break
        if chunk.section != last_section:
            sec = resource.outline[chunk.section] if chunk.section < len(resource.outline) else {}
            ref = f" ({sec['ref']})" if sec.get("ref") else ""
            parts.append(f"## {chunk.heading}{ref}")
            last_section = chunk.section
        parts.append(chunk.text)
        used += len(chunk.text)
    return {
        "resource_id": resource_id,
        "title": resource.title,
        "text": "\n\n".join(parts),
        "next_chunk": next_chunk,
    }


_TOKEN = re.compile(r"[\w][\w'-]*", re.UNICODE)


def search_resources(
    s: Session, query: str, goal_id: int | None = None, resource_ids: list[int] | None = None, limit: int = 10
) -> list[dict[str, Any]]:
    """Full-text search over ingested resources (all words first, then any word), best matches first."""
    tokens = _TOKEN.findall(query)
    if not tokens:
        raise DomainError("Search needs at least one word.")
    quoted = ['"' + tok.replace('"', "") + '"' for tok in tokens[:12]]
    filters, params = "", {"limit": max(1, min(limit, 50))}
    if goal_id is not None:
        filters += " AND r.goal_id = :goal_id"
        params["goal_id"] = goal_id
    if resource_ids:
        ids = ",".join(str(int(i)) for i in resource_ids)
        filters += f" AND r.id IN ({ids})"
    sql = text(
        "SELECT c.id, c.resource_id, c.position, c.section, c.heading, r.title, "
        "snippet(resourcechunk_fts, 1, '[', ']', ' … ', 24) AS snip "
        "FROM resourcechunk_fts JOIN resourcechunk c ON c.id = resourcechunk_fts.rowid "
        "JOIN resource r ON r.id = c.resource_id "
        f"WHERE resourcechunk_fts MATCH :q{filters} ORDER BY bm25(resourcechunk_fts, 2.0, 1.0) LIMIT :limit"
    )
    rows = s.connection().execute(sql, {**params, "q": " ".join(quoted)}).all()
    if not rows and len(quoted) > 1:
        rows = s.connection().execute(sql, {**params, "q": " OR ".join(quoted)}).all()
    resources = {r.id: r for r in s.exec(select(Resource).where(col(Resource.id).in_({row[1] for row in rows}))).all()}
    out = []
    for _chunk_id, resource_id, position, section, heading, title, snip in rows:
        outline = resources[resource_id].outline
        out.append(
            {
                "resource_id": resource_id,
                "resource": title,
                "section": section,
                "section_title": heading,
                "ref": outline[section]["ref"] if section < len(outline) else "",
                "chunk": position,
                "snippet": snip,
            }
        )
    return out


def link_resources(s: Session, goal_id: int, resource_ids: list[int]) -> int:
    get_goal(s, goal_id)
    for rid in resource_ids:
        resource = get_resource(s, rid)
        resource.goal_id = goal_id
        s.add(resource)
    return len(resource_ids)


def inbox_files(s: Session, inbox: Path) -> list[dict[str, Any]]:
    """Files in the inbox folder that can be ingested, with whether they already were."""
    from .ingest import FILE_KINDS

    inbox.mkdir(parents=True, exist_ok=True)
    done = {r.location: r.id for r in s.exec(select(Resource).where(col(Resource.location).like("inbox:%"))).all()}
    out = []
    for path in sorted(inbox.iterdir()):
        if path.is_file() and not path.name.startswith(".") and path.suffix.lower() in FILE_KINDS:
            out.append(
                {
                    "source": f"inbox:{path.name}",
                    "name": path.name,
                    "kind": FILE_KINDS[path.suffix.lower()],
                    "size_kb": round(path.stat().st_size / 1024, 1),
                    "resource_id": done.get(f"inbox:{path.name}"),
                }
            )
    return out


def extract_source(source: str, inbox: Path, max_bytes: int, allow_private: bool) -> tuple[Any, str]:
    """Read a source without touching the database. Returns the extraction and the location to store.

    source: an http(s) URL (web page, PDF, EPUB, text or a YouTube video) or "inbox:<file name>".
    """
    from . import ingest

    source = source.strip()
    try:
        if source.startswith("inbox:"):
            path = resolve_inbox_path(inbox, source.removeprefix("inbox:"))
            if path.stat().st_size > max_bytes:
                raise DomainError(f"{path.name} is larger than {max_bytes // 1_000_000} MB.")
            return ingest.extract_file(path), f"inbox:{path.name}"
        if source.startswith(("http://", "https://")):
            return ingest.extract_url(source, max_bytes, allow_private), source
    except ingest.IngestError as exc:
        raise DomainError(str(exc)) from exc
    except OSError as exc:
        raise DomainError(f"Could not read {source}: {exc}") from exc
    raise DomainError("source must be an http(s) link or 'inbox:<file name>'. For pasted text use add_text_resource.")


def resolve_inbox_path(inbox: Path, name: str) -> Path:
    path = (inbox / name).resolve()
    if inbox.resolve() not in path.parents or not path.is_file():
        raise DomainError(f"No file named {name!r} in the inbox. Call list_inbox to see what is there.")
    return path


# --- one-call views for agents ---------------------------------------------------


def roadmap_outline(s: Session, goal_id: int) -> str:
    """A compact text outline of a goal's roadmap with hours, for showing the learner."""
    tree = goal_tree(s, goal_id)
    lines = [f"{tree['title']} ({tree['status']}, {tree['hours_total']:g} h)"]
    for i, m in enumerate(tree["modules"], start=1):
        lines.append(f"{i}. {m['title']}" + (f" (milestone: {m['milestone']})" if m["milestone"] else ""))

        def walk(nodes: list[dict[str, Any]], indent: str) -> None:
            for n in nodes:
                label = f"{n['title']} ({n['est_hours']:g} h)"
                lines.append(f"{indent}- {label}" if n["kind"] == "topic" else f"{indent}- [section] {label}")
                walk(n["children"], indent + "   ")

        walk(m["topics"], "   ")
    return "\n".join(lines)


def overview(s: Session, inbox: Path) -> dict[str, Any]:
    """Everything an agent needs to start a conversation, in one call."""
    from . import dates, replan, review, revision  # they build on services

    profile = get_profile(s)
    day = today(s)
    goals = []
    for g in list_goals(s):
        tree = goal_tree(s, g.id or 0)
        plan = s.exec(select(DailyPlan).where(DailyPlan.goal_id == g.id, DailyPlan.day == day)).first()
        plan_info = None
        if plan is not None:
            blocks = s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id)).all()
            plan_info = {
                "blocks": len(blocks),
                "done": sum(1 for b in blocks if b.status == BlockStatus.DONE),
                "skipped": sum(1 for b in blocks if b.status == BlockStatus.SKIPPED),
            }
        logged_today = s.exec(select(LogEntry).where(LogEntry.goal_id == g.id, LogEntry.day == day)).all()
        waiting = s.exec(
            select(Suggestion.id).where(Suggestion.goal_id == g.id, Suggestion.status == SuggestionStatus.PROPOSED)
        ).all()
        goals.append(
            {
                "id": g.id,
                "title": g.title,
                "status": g.status,
                "paused": g.paused_at is not None,
                "target_date": g.target_date.isoformat() if g.target_date else None,
                "hours_per_week": g.hours_per_week,
                "coverage_pct": tree["coverage_pct"],
                "hours_total": tree["hours_total"],
                "modules": len(tree["modules"]),
                "gaps": len(stored_gaps(s, g.id or 0)) if g.status == "draft" else 0,
                "plan_today": plan_info,
                "logs_today": len(logged_today),
                "open_proposals": len(waiting),
                "weekly_review_due": review.is_due(s, g),
                "revisions_due": revision.due_count(s, g),
                "replan_offer": g.status == "active" and g.paused_at is None and replan.replan_offer(s, g.id or 0),
            }
        )
    last = s.exec(select(ActionLog).order_by(col(ActionLog.id).desc()).limit(3)).all()
    from . import focus  # focus builds on services

    focuses = [
        {
            "id": f["id"],
            "goal_id": f["goal_id"],
            "title": f["title"],
            "status": f["status"],
            "done": f["done"],
            "total": f["total"],
            "target_date": f["target_date"],
            "next": f["next"]["title"] if f["next"] else None,
        }
        for f in focus.list_focuses(s)
    ]
    return {
        "today": day.isoformat(),
        "profile": profile.model_dump(mode="json", exclude={"id", "updated_at"}),
        "profile_hint": "The time zone is still UTC: ask the learner for theirs once."
        if profile.timezone == "UTC"
        else "",
        "goals": goals,
        "focuses": focuses,
        "dates": dates.soon(s),
        "day_budget": day_budget(s, day),
        "inbox_waiting": [f["source"] for f in inbox_files(s, inbox) if f["resource_id"] is None],
        "resources": len(s.exec(select(Resource.id)).all()),
        "recent_changes": [a.summary for a in last],
    }
