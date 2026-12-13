"""Database schema. See docs/plan.md, "Data model".

Mastery is never edited in place: a topic's current level is derived from its
latest MasteryEvent, so every percentage can be traced back to its evidence.
"""

from datetime import UTC, date, datetime
from enum import IntEnum, StrEnum
from typing import Any

from sqlalchemy import JSON, Column, UniqueConstraint
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(UTC)


class Mastery(IntEnum):
    NOT_STARTED = 0
    INTRODUCED = 1
    PRACTICED = 2
    APPLIED = 3


class PlanMode(StrEnum):
    LEARN = "learn"
    PRACTICE = "practice"
    CODE = "code"
    PROJECT = "project"
    REVISE = "revise"
    MIXED = "mixed"


class SuggestionType(StrEnum):
    NEW = "new"  # topics beyond the original goal
    DEEPEN = "deepen"  # go deeper on a topic (usually subtopics)
    GAP = "gap"  # a missing prerequisite
    ADJUST = "adjust"  # estimates, renames, removals
    REPLAN = "replan"  # behind pace: move the target date or cut not-started topics


class SuggestionStatus(StrEnum):
    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"


# --- learner & goals -------------------------------------------------------


class LearnerProfile(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str = ""
    default_hours: float = 2.0
    preferred_window: str = ""
    preferred_modes: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    level: str = "intermediate"
    notes: str = ""
    # "How I learn": the learner's own Markdown page every agent (and Plan with AI) reads before planning.
    how_i_learn: str = Field(default="", sa_column_kwargs={"server_default": ""})
    timezone: str = "UTC"  # IANA name; decides what "today" means for plans and logs
    updated_at: datetime = Field(default_factory=utcnow)


class Goal(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    slug: str = Field(index=True, unique=True)
    description: str = ""
    target_date: date | None = None
    hours_per_week: float | None = None
    status: str = "draft"  # draft | active
    version: int = 1
    archived: bool = False
    paused_at: datetime | None = None  # a paused active goal keeps its data but is not planned
    created_at: datetime = Field(default_factory=utcnow)


class GoalVersion(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    goal_id: int = Field(foreign_key="goal.id", index=True)
    version: int
    reason: str
    diff: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)


class Module(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("goal_id", "slug"),)
    id: int | None = Field(default=None, primary_key=True)
    goal_id: int = Field(foreign_key="goal.id", index=True)
    title: str
    slug: str
    position: int = 0
    guide_md: str = ""
    milestone: str = ""
    target_date: date | None = None  # optional: finish this module by (dates.py)
    # Soft removal, like topics: the learner removed it, its history stays.
    removed: bool = Field(default=False, sa_column_kwargs={"server_default": "0"})


class Topic(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("module_id", "slug"),)
    id: int | None = Field(default=None, primary_key=True)
    module_id: int = Field(foreign_key="module.id", index=True)
    parent_id: int | None = Field(default=None, foreign_key="topic.id")
    # "section" groups topics (module › section › subsection › topic) and carries no weight of its
    # own; "topic" is atomic: it has the hours, the detail and the mastery.
    kind: str = Field(default="topic", sa_column_kwargs={"server_default": "topic"})
    title: str
    slug: str
    position: int = 0
    est_hours: float = Field(default=1.0, gt=0)
    description: str = ""
    # What to understand, what the learner can do when done, and how to work through it.
    concepts: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False, server_default="[]"))
    outcomes: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False, server_default="[]"))
    approach: str = Field(default="", sa_column_kwargs={"server_default": ""})
    prerequisite_ids: list[int] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    source_refs: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    removed: bool = False


class Resource(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    goal_id: int | None = Field(default=None, foreign_key="goal.id", index=True)
    kind: str  # web | pdf | epub | video | text
    title: str = ""
    location: str = ""  # URL, inbox file name, or empty for pasted text
    # [{"index", "title", "level", "ref", "chunk"}]: ref is a page or chapter; chunk is the first chunk
    outline: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    status: str = "pending"  # pending | ingested | failed
    words: int = 0
    error: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class ResourceChunk(SQLModel, table=True):
    """A searchable piece of a resource (indexed by the resourcechunk_fts FTS5 table)."""

    id: int | None = Field(default=None, primary_key=True)
    resource_id: int = Field(foreign_key="resource.id", index=True)
    position: int
    section: int = 0  # index into Resource.outline
    heading: str = ""
    text: str


# --- daily loop ------------------------------------------------------------


class DailyPlan(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("goal_id", "day"),)
    id: int | None = Field(default=None, primary_key=True)
    goal_id: int = Field(foreign_key="goal.id", index=True)
    day: date
    hours: float
    window: str = ""
    mode: PlanMode = PlanMode.MIXED
    level: str = ""
    summary: str = ""
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class BlockStatus(StrEnum):
    TODO = "todo"
    DONE = "done"
    SKIPPED = "skipped"


class PlanBlock(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    plan_id: int = Field(foreign_key="dailyplan.id", index=True)
    topic_id: int | None = Field(default=None, foreign_key="topic.id")
    position: int = 0
    title: str = ""
    start: str = ""  # "HH:MM" in the learner's time zone, optional
    minutes: int
    mode: PlanMode = PlanMode.LEARN
    deliverable: str = ""
    reason: str = ""  # why the agent picked this block
    # Concrete learning steps for the block, and what to use: [{"title", "url", "resource_id", "section", "note"}]
    steps: list[str] = Field(default_factory=list, sa_column=Column(JSON, nullable=False, server_default="[]"))
    sources: list[dict[str, Any]] = Field(
        default_factory=list, sa_column=Column(JSON, nullable=False, server_default="[]")
    )
    status: str = BlockStatus.TODO.value
    note: str = ""  # the learner's note when ticking or skipping
    completed_at: datetime | None = None


class LogEntry(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    goal_id: int = Field(foreign_key="goal.id", index=True)
    day: date
    hours: float | None = None
    raw_text: str
    created_at: datetime = Field(default_factory=utcnow)
    # Set when the agent records matches; None means the log still waits for matching.
    matched_at: datetime | None = None
    coverage_before: float | None = None
    coverage_after: float | None = None


class EvidenceKind(StrEnum):
    READ = "read"
    WATCH = "watch"
    EXERCISE = "exercise"
    CODE = "code"
    PROJECT = "project"
    TEACH = "teach"
    QUIZ = "quiz"  # a quiz passed on the dashboard or in chat (see quiz.py); never past practiced


class FocusStatus(StrEnum):
    PROPOSED = "proposed"  # an agent suggested it; the learner starts or dismisses it
    ACTIVE = "active"  # being worked on (it reads as done once every item is done)
    CLOSED = "closed"  # finished or put away by the learner


class Focus(SQLModel, table=True):
    """A short-term goal: roadmap topics to finish, with no daily deadline. The learner picks any part
    of a roadmap (a module, section or topic); the focus holds the atomic topics under it."""

    id: int | None = Field(default=None, primary_key=True)
    goal_id: int = Field(foreign_key="goal.id", index=True)
    title: str
    note: str = ""
    target_date: date | None = None
    status: str = FocusStatus.ACTIVE.value
    created_by: str = "you"  # "you" or "agent"
    # What was picked, for showing it back: [{"kind": "module" | "section" | "topic", "id": 3, "title": "..."}]
    picks: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
    closed_at: datetime | None = None


class FocusItem(SQLModel, table=True):
    """One atomic topic in a focus. It is done while its mastery event stands: undoing or voiding the
    event (by undo, or a log being undone) makes it open again, so done is never stored twice."""

    id: int | None = Field(default=None, primary_key=True)
    focus_id: int = Field(foreign_key="focus.id", index=True)
    topic_id: int = Field(foreign_key="topic.id", index=True)
    position: int = 0
    round: int = 1  # how many times this topic has been in a focus, this one included
    target_level: int = 1  # the mastery finishing it records (the next level up, by default)
    event_id: int | None = Field(default=None, foreign_key="masteryevent.id")
    done_at: datetime | None = None
    note: str = ""


class MasteryEvent(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    topic_id: int = Field(foreign_key="topic.id", index=True)
    log_id: int | None = Field(default=None, foreign_key="logentry.id", index=True)
    # The learning day the evidence belongs to (the log's day), so coverage can be computed "as of" a day.
    day: date = Field(default_factory=date.today, index=True)
    level: Mastery
    previous_level: Mastery = Mastery.NOT_STARTED
    confidence: float = 1.0
    evidence: str = ""
    evidence_kind: str = ""
    learner_confirmed: bool = False
    # Who set the level: "agent" (matched from a log) or "you" (the learner, by hand).
    set_by: str = Field(default="agent", sa_column_kwargs={"server_default": "agent"})
    created_at: datetime = Field(default_factory=utcnow)
    voided_at: datetime | None = None  # set when the learner undoes the matching; the row stays as history


class ItemCheck(SQLModel, table=True):
    """A concept or outcome of a topic marked done (or not done again). Append-only like
    MasteryEvent: the latest event per (topic, kind, item) that is not voided is the state."""

    id: int | None = Field(default=None, primary_key=True)
    topic_id: int = Field(foreign_key="topic.id", index=True)
    log_id: int | None = Field(default=None, foreign_key="logentry.id", index=True)
    kind: str  # concept | outcome
    # The item's text when it was marked; matched case- and space-insensitively, so an edit that
    # rewrites an item leaves it unmarked.
    item: str
    done: bool = True
    day: date = Field(default_factory=date.today)
    evidence: str = ""
    set_by: str = "agent"  # "agent" (from a log) or "you" (the learner, by hand)
    created_at: datetime = Field(default_factory=utcnow)
    voided_at: datetime | None = None  # set by undo; the row stays as history


class Recall(StrEnum):
    GOOD = "good"  # remembered it: the next revision comes one step later
    HARD = "hard"  # remembered with effort: the same gap again
    FORGOT = "forgot"  # back to the start of the ladder


class RevisionEvent(SQLModel, table=True):
    """A topic revised, with how well the learner remembered it. Append-only like MasteryEvent:
    undo voids rows. Revising never changes mastery; the schedule is computed (revision.py)."""

    id: int | None = Field(default=None, primary_key=True)
    topic_id: int = Field(foreign_key="topic.id", index=True)
    day: date = Field(default_factory=date.today, index=True)
    recall: str = Recall.GOOD.value
    note: str = ""
    log_id: int | None = Field(default=None, foreign_key="logentry.id", index=True)
    block_id: int | None = None  # the plan block it was ticked from (no key: plans can be replaced)
    set_by: str = "agent"  # "agent" or "you"
    created_at: datetime = Field(default_factory=utcnow)
    voided_at: datetime | None = None


class Quiz(SQLModel, table=True):
    """Questions about one atomic topic, each checking one of its concepts or outcomes (quiz.py)."""

    id: int | None = Field(default=None, primary_key=True)
    topic_id: int = Field(foreign_key="topic.id", index=True)
    title: str = ""
    # [{"id": "q1", "kind": "choice" | "short", "prompt", "choices": [...], "answer", "explanation",
    #   "concept", "outcome"}]
    questions: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    created_by: str = "agent"  # "agent", "you" or "ai"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)
    removed_at: datetime | None = None  # removed softly: attempts keep their quiz


class QuizAttempt(SQLModel, table=True):
    """One go at a quiz. Append-only: undo voids it, with the revision, marks and log it made."""

    id: int | None = Field(default=None, primary_key=True)
    quiz_id: int = Field(foreign_key="quiz.id", index=True)
    day: date = Field(default_factory=date.today)
    # [{"question_id", "answer", "grade": "right" | "partly" | "wrong"}]
    results: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    score_pct: float = 0
    log_id: int | None = Field(default=None, foreign_key="logentry.id")
    revision_id: int | None = Field(default=None, foreign_key="revisionevent.id")
    set_by: str = "you"  # "you" (on the dashboard) or "agent" (in chat, after the learner agreed)
    created_at: datetime = Field(default_factory=utcnow)
    voided_at: datetime | None = None


class CoverageSnapshot(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("goal_id", "day"),)
    id: int | None = Field(default=None, primary_key=True)
    goal_id: int = Field(foreign_key="goal.id", index=True)
    day: date
    coverage_pct: float
    hours_covered: float
    goal_version: int


class WeeklyReview(SQLModel, table=True):
    """The saved part of a goal's weekly review (see review.py). Moved, Stuck and Decisions are
    computed on read from mastery events, item checks, plans and proposals, so undo keeps them
    true; `figures` freezes the week's numbers at save time for next week's comparison."""

    __table_args__ = (UniqueConstraint("goal_id", "week_start"),)
    id: int | None = Field(default=None, primary_key=True)
    goal_id: int = Field(foreign_key="goal.id", index=True)
    week_start: date  # a Monday, in the learner's time zone
    figures: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    summary: str = ""
    # [{"text": "...", "topic_id": 12 | None}], at most three
    next_actions: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON, nullable=False))
    reflection: str = ""  # the learner's own words
    created_by: str = "agent"  # who wrote it last: "agent" or "you"
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# --- notes, suggestions, audit -------------------------------------------


class NoteSheet(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    topic_id: int = Field(foreign_key="topic.id", index=True, unique=True)
    path: str  # relative to the notes repo
    title: str
    last_commit: str = ""
    # A copy of the sheet for search (indexed by notesheet_fts); the git repo stays the source of truth.
    body: str = ""
    words: int = 0
    updated_at: datetime = Field(default_factory=utcnow)


class Suggestion(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    goal_id: int = Field(foreign_key="goal.id", index=True)
    type: SuggestionType
    title: str
    reason: str
    change: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))  # {"ops": [...]}
    impact: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    source: str = ""  # what prompted it, e.g. "log 12" or "learner asked"
    status: SuggestionStatus = SuggestionStatus.PROPOSED
    decision_note: str = ""
    goal_version: int | None = None  # the goal version an approval created
    created_at: datetime = Field(default_factory=utcnow)
    resolved_at: datetime | None = None


class ActionLog(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    tool: str
    summary: str
    # Who made the change: "agent" (MCP tools), "you" (the dashboard) or "ai" (Plan with AI).
    actor: str = Field(default="agent", sa_column_kwargs={"server_default": "agent"})
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON, nullable=False))
    created_at: datetime = Field(default_factory=utcnow)
    undone_at: datetime | None = None


class Revision(SQLModel, table=True):
    """Single row bumped on every write; the dashboard's SSE stream watches it.

    Works across processes, so an MCP client using stdio still updates the dashboard.
    """

    id: int = Field(default=1, primary_key=True)
    value: int = 0
