"""Domain services. The MCP tools and the REST API both call these; nothing else writes."""

from collections.abc import Iterable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func
from sqlmodel import Session, col, select

from . import coverage
from .models import (
    ActionLog,
    BlockStatus,
    CoverageSnapshot,
    DailyPlan,
    EvidenceKind,
    Goal,
    GoalVersion,
    LearnerProfile,
    LogEntry,
    Mastery,
    MasteryEvent,
    Module,
    NoteSheet,
    PlanBlock,
    PlanMode,
    Revision,
    Topic,
    utcnow,
)
from .notes_repo import NotesRepo, slugify


class DomainError(ToolError):
    """A request the rules refuse. The message reaches the agent (MCP) or the dashboard (HTTP 404) as-is."""


# --- inputs -----------------------------------------------------------------


class TopicIn(BaseModel):
    title: str = Field(min_length=1)
    est_hours: float = Field(gt=0, description="Estimated hours to reach 'applied' level.")
    description: str = ""
    subtopics: list["TopicIn"] = Field(default_factory=list)


class ModuleIn(BaseModel):
    title: str = Field(min_length=1)
    guide_md: str = Field(default="", description="Markdown guide for the module.")
    milestone: str = ""
    topics: list[TopicIn] = Field(default_factory=list)


class ProfileIn(BaseModel):
    name: str | None = None
    default_hours: float | None = Field(default=None, gt=0, le=16)
    preferred_window: str | None = None
    preferred_modes: list[str] | None = None
    level: str | None = None
    notes: str | None = None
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
    topic_id: int = Field(description="A leaf topic of the log's goal (a topic without subtopics).")
    level: int = Field(ge=1, le=3, description="New mastery: 1 introduced, 2 practiced, 3 applied.")
    confidence: float = Field(ge=0, le=1, description="How sure you are that the log shows this topic at this level.")
    evidence: str = Field(min_length=1, description="The words from the log that show it.")
    evidence_kind: EvidenceKind
    learner_confirmed: bool = Field(
        default=False, description=f"Set only after the learner confirmed a match below {CONFIRM_BELOW} confidence."
    )


# A plan's blocks must add up to the target hours within this share.
PLAN_TOLERANCE = 0.10
STUCK_AFTER_DAYS = 7


class BlockIn(BaseModel):
    title: str = Field(min_length=1, description="What to do, e.g. 'Build a two-container bridge network'.")
    minutes: int = Field(ge=5, le=480)
    mode: PlanMode = PlanMode.LEARN
    topic_id: int | None = Field(default=None, description="The roadmap topic this block works on, if any.")
    deliverable: str = Field(default="", description="A concrete result that shows the block is done.")
    start: str = Field(default="", description="Optional start time 'HH:MM' in the learner's time zone.")
    reason: str = Field(default="", description="One line on why this block, e.g. 'stuck at introduced for 9 days'.")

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


def record_action(s: Session, tool: str, summary: str, payload: dict[str, Any] | None = None) -> None:
    s.add(ActionLog(tool=tool, summary=summary, payload=payload or {}))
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
        description=description,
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


def set_goal_structure(s: Session, goal_id: int, modules: list[ModuleIn]) -> dict[str, int]:
    """Replace a DRAFT goal's modules and topics.

    Once a goal is active, changes must go through propose-approve (Phase 1),
    so this refuses active goals.
    """
    goal = get_goal(s, goal_id)
    if goal.status != "draft":
        raise DomainError(
            "This goal is active. Changes to an active goal must be proposed and approved by the learner."
        )
    old_modules = s.exec(select(Module).where(Module.goal_id == goal_id)).all()
    for m in old_modules:
        for t in s.exec(select(Topic).where(Topic.module_id == m.id)).all():
            s.delete(t)
        s.delete(m)
    s.flush()

    n_topics = 0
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
        for t_pos, t_in in enumerate(m_in.topics):
            parent = Topic(
                module_id=module.id or 0,
                title=t_in.title,
                slug=slugify(t_in.title),
                position=t_pos,
                est_hours=t_in.est_hours,
                description=t_in.description,
            )
            s.add(parent)
            s.flush()
            n_topics += 1
            for st_pos, st_in in enumerate(t_in.subtopics):
                s.add(
                    Topic(
                        module_id=module.id or 0,
                        parent_id=parent.id,
                        title=st_in.title,
                        slug=f"{parent.slug}--{slugify(st_in.title)}",
                        position=st_pos,
                        est_hours=st_in.est_hours,
                        description=st_in.description,
                    )
                )
                n_topics += 1
    s.flush()
    return {"modules": len(modules), "topics": n_topics}


def activate_goal(s: Session, goal_id: int) -> Goal:
    goal = get_goal(s, goal_id)
    if goal.status == "active":
        return goal
    has_topics = s.exec(select(func.count()).select_from(Topic).join(Module).where(Module.goal_id == goal_id)).one()
    if not has_topics:
        raise DomainError("Add modules and topics before activating the goal.")
    goal.status = "active"
    s.add(goal)
    s.add(GoalVersion(goal_id=goal_id, version=goal.version, reason="Roadmap approved by the learner", diff={}))
    return goal


# --- mastery & coverage -------------------------------------------------------


def current_mastery(s: Session, topic_ids: list[int], as_of: date | None = None) -> dict[int, Mastery]:
    """Latest mastery level per topic (0 when no events), optionally counting only events up to a day."""
    result = {tid: Mastery.NOT_STARTED for tid in topic_ids}
    if not topic_ids:
        return result
    query = select(MasteryEvent).where(col(MasteryEvent.topic_id).in_(topic_ids))
    if as_of is not None:
        query = query.where(MasteryEvent.day <= as_of)
    for ev in s.exec(query.order_by(col(MasteryEvent.id))).all():
        result[ev.topic_id] = Mastery(ev.level)
    return result


def _goal_topics(s: Session, goal_id: int) -> list[Topic]:
    query = select(Topic).join(Module).where(Module.goal_id == goal_id)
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


def _leaf_topics(topics: list[Topic]) -> list[Topic]:
    """Topics that carry weight: subtopics, plus topics that have none."""
    parents = {t.parent_id for t in topics if t.parent_id is not None}
    return [t for t in topics if t.id not in parents and not t.removed]


def goal_tree(s: Session, goal_id: int) -> dict[str, Any]:
    goal = get_goal(s, goal_id)
    modules = s.exec(select(Module).where(Module.goal_id == goal_id).order_by(col(Module.position))).all()
    all_topics = s.exec(select(Topic).join(Module).where(Module.goal_id == goal_id).order_by(col(Topic.position))).all()
    mastery = current_mastery(s, [t.id for t in all_topics if t.id is not None])
    notes = {n.topic_id for n in s.exec(select(NoteSheet)).all()}

    def topic_dict(t: Topic) -> dict[str, Any]:
        children = [c for c in all_topics if c.parent_id == t.id]
        return {
            "id": t.id,
            "title": t.title,
            "est_hours": t.est_hours,
            "mastery": int(mastery.get(t.id or 0, Mastery.NOT_STARTED)),
            "has_note": t.id in notes,
            "subtopics": [topic_dict(c) for c in children],
        }

    out_modules = []
    for m in modules:
        m_topics = [t for t in all_topics if t.module_id == m.id]
        cov = coverage.compute(coverage.TopicState(t.est_hours, mastery[t.id or 0]) for t in _leaf_topics(m_topics))
        out_modules.append(
            {
                "id": m.id,
                "title": m.title,
                "milestone": m.milestone,
                "coverage_pct": cov.pct,
                "topics": [topic_dict(t) for t in m_topics if t.parent_id is None],
            }
        )

    overall = coverage.compute(
        coverage.TopicState(t.est_hours, mastery[t.id or 0]) for t in _leaf_topics(list(all_topics))
    )
    return {
        "id": goal.id,
        "title": goal.title,
        "status": goal.status,
        "version": goal.version,
        "target_date": goal.target_date.isoformat() if goal.target_date else None,
        "coverage_pct": overall.pct,
        "hours_covered": overall.hours_covered,
        "hours_total": overall.hours_total,
        "modules": out_modules,
    }


def progress_snapshot(s: Session, goal_id: int) -> dict[str, Any]:
    tree = goal_tree(s, goal_id)
    leaves: list[dict[str, Any]] = []

    def walk(items: list[dict[str, Any]]) -> None:
        for t in items:
            if t["subtopics"]:
                walk(t["subtopics"])
            else:
                leaves.append(t)

    for m in tree["modules"]:
        walk(m["topics"])
    counts = {level.name.lower(): 0 for level in Mastery}
    for t in leaves:
        counts[Mastery(t["mastery"]).name.lower()] += 1
    return {
        "goal_id": goal_id,
        "title": tree["title"],
        "status": tree["status"],
        "coverage_pct": tree["coverage_pct"],
        "hours_covered": tree["hours_covered"],
        "hours_total": tree["hours_total"],
        "topics_by_mastery": counts,
        "modules": [{"title": m["title"], "coverage_pct": m["coverage_pct"]} for m in tree["modules"]],
        "next_unstarted": [t["title"] for t in leaves if t["mastery"] == 0][:5],
        "today": today_summary(s, goal_id),
    }


# --- logs -------------------------------------------------------------------


def _topic_paths(s: Session, goal_id: int) -> tuple[list[Topic], dict[int, str]]:
    """Leaf topics of a goal and a readable path for each ("Module › Parent › Topic")."""
    topics = _goal_topics(s, goal_id)
    by_id = {t.id: t for t in topics}
    modules = {m.id: m.title for m in s.exec(select(Module).where(Module.goal_id == goal_id)).all()}
    paths: dict[int, str] = {}
    for t in topics:
        parts = [modules.get(t.module_id, "")]
        if t.parent_id is not None and t.parent_id in by_id:
            parts.append(by_id[t.parent_id].title)
        parts.append(t.title)
        paths[t.id or 0] = " › ".join(p for p in parts if p)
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
            }
            for t in leaves
        ],
        "next_step": (
            "Match the log to these topics, then call record_log_matches. Ask the learner about any match "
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
    mastery = current_mastery(s, [t for t in leaf_ids if t is not None])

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
    if problems:
        raise DomainError("Nothing was recorded. Fix these and call again: " + "; ".join(problems) + ".")

    before = goal_coverage(s, goal.id or 0)
    applied: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for m in matches:
        current = mastery[m.topic_id]
        if m.level <= current:
            skipped.append({"topic_id": m.topic_id, "path": paths[m.topic_id], "reason": f"already at {int(current)}"})
            continue
        s.add(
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
        applied.append({"topic_id": m.topic_id, "path": paths[m.topic_id], "from": int(current), "to": m.level})
    s.flush()

    after = goal_coverage(s, goal.id or 0)
    if log.coverage_before is None:
        log.coverage_before = before.pct
    log.coverage_after = after.pct
    log.matched_at = utcnow()
    s.add(log)
    refresh_snapshots(s, goal.id or 0, since=log.day)
    return {
        "log_id": log.id,
        "applied": applied,
        "skipped": skipped,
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
    events = s.exec(select(MasteryEvent).where(col(MasteryEvent.log_id).in_(ids)).order_by(col(MasteryEvent.id))).all()
    _, titles = _topic_paths(s, goal_id)
    return [_log_dict(s, log, [e for e in events if e.log_id == log.id], titles) for log in logs]


def get_log(s: Session, log_id: int) -> dict[str, Any]:
    log = _get_log(s, log_id)
    events = s.exec(select(MasteryEvent).where(MasteryEvent.log_id == log_id).order_by(col(MasteryEvent.id))).all()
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
    more, then the next unstarted topics in roadmap order, then topics in progress to deepen.
    """
    goal = get_goal(s, goal_id)
    if goal.status != "active":
        raise DomainError("Plans are for active goals. Approve and activate the roadmap first.")
    leaves, paths = _topic_paths(s, goal_id)
    ids = [t.id for t in leaves if t.id is not None]
    mastery = current_mastery(s, ids)
    learner_today = today(s)
    last_day: dict[int, date] = {}
    for ev in s.exec(select(MasteryEvent).where(col(MasteryEvent.topic_id).in_(ids))).all():
        last_day[ev.topic_id] = max(last_day.get(ev.topic_id, ev.day), ev.day)

    started = [i for i, t in enumerate(leaves) if mastery[t.id or 0] > 0]
    frontier = max(started, default=-1)
    prereqs_of_started = {p for t in leaves if mastery[t.id or 0] > 0 for p in t.prerequisite_ids}

    def remaining(t: Topic) -> float:
        return round(t.est_hours * (1 - coverage.CREDIT[mastery[t.id or 0]]), 2)

    ranked: list[tuple[int, int, Topic, str]] = []
    for i, t in enumerate(leaves):
        level = mastery[t.id or 0]
        if level == Mastery.NOT_STARTED and (i < frontier or t.id in prereqs_of_started):
            ranked.append((0, i, t, "gap: comes before topics you have already started"))
        elif level == Mastery.INTRODUCED and (learner_today - last_day[t.id or 0]).days >= STUCK_AFTER_DAYS:
            days = (learner_today - last_day[t.id or 0]).days
            ranked.append((1, i, t, f"stuck: introduced {days} days ago and not practised since"))
        elif level == Mastery.NOT_STARTED:
            ranked.append((2, i, t, "next: the next unstarted topic in roadmap order"))
        elif level in (Mastery.INTRODUCED, Mastery.PRACTICED):
            ranked.append((3, i, t, f"deepen: at {level.name.lower()}, not applied yet"))
    ranked.sort(key=lambda r: (r[0], r[1]))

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
        "defaults": {
            "hours": profile.default_hours,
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
    goal_topic_ids = {t.id for t in _goal_topics(s, goal_id) if not t.removed}
    for b in blocks:
        if b.topic_id is not None and b.topic_id not in goal_topic_ids:
            problems.append(f"topic {b.topic_id} is not part of '{goal.title}'")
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
    plan.hours, plan.mode, plan.window, plan.level, plan.summary = hours, mode, window, level, summary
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
            )
        )
    s.flush()
    return plan


def plan_dict(s: Session, plan: DailyPlan) -> dict[str, Any]:
    blocks = s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id).order_by(col(PlanBlock.position))).all()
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


# --- notes ------------------------------------------------------------------


def write_note_sheet(s: Session, repo: NotesRepo, topic_id: int, markdown: str) -> NoteSheet:
    topic = s.get(Topic, topic_id)
    if topic is None:
        raise DomainError(f"No topic with id {topic_id}.")
    module = s.get(Module, topic.module_id)
    assert module is not None
    goal = get_goal(s, module.goal_id)
    rel_path = f"{goal.slug}/{module.position + 1:02d}-{module.slug}/{topic.slug}.md"
    sha = repo.write(rel_path, markdown, f"notes: {topic.title}")
    sheet = s.exec(select(NoteSheet).where(NoteSheet.topic_id == topic_id)).first()
    if sheet is None:
        sheet = NoteSheet(topic_id=topic_id, path=rel_path, title=topic.title)
    sheet.path, sheet.last_commit, sheet.updated_at = rel_path, sha, utcnow()
    s.add(sheet)
    return sheet
