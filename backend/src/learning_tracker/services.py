"""Domain services. The MCP tools and the REST API both call these; nothing else writes."""

from datetime import date
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlmodel import Session, col, select

from . import coverage
from .models import (
    ActionLog,
    Goal,
    GoalVersion,
    LearnerProfile,
    Mastery,
    MasteryEvent,
    Module,
    NoteSheet,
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


def current_mastery(s: Session, topic_ids: list[int]) -> dict[int, Mastery]:
    """Latest mastery level per topic (0 when no events)."""
    result = {tid: Mastery.NOT_STARTED for tid in topic_ids}
    if not topic_ids:
        return result
    rows = s.exec(
        select(MasteryEvent).where(col(MasteryEvent.topic_id).in_(topic_ids)).order_by(col(MasteryEvent.id))
    ).all()
    for ev in rows:
        result[ev.topic_id] = Mastery(ev.level)
    return result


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
    }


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
