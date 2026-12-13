"""Spaced revision: learned topics come back just before they would be forgotten.

The schedule is computed, never stored as truth (like coverage):

- A topic enters it once it is Introduced or higher. Its clock starts on the day of its latest
  mastery event (a level change is new material, so the ladder starts again).
- Gaps follow LADDER (1, 3, 7, 21, 60 days, then every 60). Each revision (`RevisionEvent`,
  append-only, voided by undo) is rated: good moves one step on, hard keeps the step, forgot goes
  back to the first step. The next revision is due the gap after the last revision.
- Revising never changes mastery: only logs (and the learner by hand) do.

Revisions come from: a log match at or below the topic's level (a good revision tied to the log,
so undoing the log voids it), a ticked revise block (the learner says how well they remembered),
the learner on Now, and `record_revision` from the learner's own words.
"""

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlmodel import Session, col, func, select

from . import services
from .models import Goal, Mastery, MasteryEvent, Module, Recall, RevisionEvent, Topic, utcnow
from .services import DomainError, Text

LADDER = (1, 3, 7, 21, 60)
HORIZON_DAYS = 7


class RevisionIn(BaseModel):
    recall: Recall = Field(description="good: remembered it; hard: with effort; forgot: back to the start.")
    note: Text = Field(default="", max_length=1000)


def _live(s: Session, query: Any) -> list[Any]:
    return list(s.exec(query).all())


def topic_schedules(s: Session, topics: Iterable[Topic], today: date) -> dict[int, dict[str, Any]]:
    """The revision schedule of every started topic among `topics` (others are left out)."""
    ids = [t.id for t in topics if t.id is not None]
    if not ids:
        return {}
    latest: dict[int, MasteryEvent] = {}
    for ev in _live(
        s,
        select(MasteryEvent)
        .where(col(MasteryEvent.topic_id).in_(ids), col(MasteryEvent.voided_at).is_(None))
        .order_by(col(MasteryEvent.id)),
    ):
        latest[ev.topic_id] = ev
    revisions: dict[int, list[RevisionEvent]] = {}
    for r in _live(
        s,
        select(RevisionEvent)
        .where(col(RevisionEvent.topic_id).in_(ids), col(RevisionEvent.voided_at).is_(None))
        .order_by(col(RevisionEvent.day), col(RevisionEvent.id)),
    ):
        revisions.setdefault(r.topic_id, []).append(r)

    out: dict[int, dict[str, Any]] = {}
    for tid, ev in latest.items():
        if ev.level < Mastery.INTRODUCED:
            continue
        step, last, done = 0, ev.day, 0
        for r in revisions.get(tid, []):
            if r.day < ev.day:
                continue  # before the latest level change: that ladder is over
            done += 1
            if r.recall == Recall.GOOD:
                step += 1
            elif r.recall == Recall.FORGOT:
                step = 0
            last = r.day
        gap = LADDER[min(step, len(LADDER) - 1)]
        due = last + timedelta(days=gap)
        out[tid] = {
            "topic_id": tid,
            "level": int(ev.level),
            "learned_on": ev.day.isoformat(),
            "last_revised": last.isoformat() if done else None,
            "revisions": done,
            "step": min(step, len(LADDER) - 1) + 1,
            "steps": len(LADDER),
            "gap_days": gap,
            "due": due.isoformat(),
            "is_due": due <= today,
            "overdue_days": max(0, (today - due).days),
        }
    return out


def _running_goals(s: Session, goal_id: int | None) -> list[Goal]:
    goals = [g for g in services.list_goals(s) if g.status == "active" and g.paused_at is None]
    return [g for g in goals if goal_id is None or g.id == goal_id]


def queue(s: Session, goal_id: int | None = None, horizon_days: int = HORIZON_DAYS) -> dict[str, Any]:
    """Topics due or overdue for revision, then those due within the horizon, for running goals."""
    today = services.today(s)
    if goal_id is not None:
        goal = services.get_goal(s, goal_id)
        if goal.status != "active":
            raise DomainError("Revision is for active goals. Approve and activate the roadmap first.")
    due: list[dict[str, Any]] = []
    upcoming: list[dict[str, Any]] = []
    for g in _running_goals(s, goal_id):
        leaves, paths = services._topic_paths(s, g.id or 0)
        module_ids = list(
            s.exec(
                select(Module.id)
                .where(Module.goal_id == g.id, col(Module.removed).is_(False))
                .order_by(col(Module.position))
            ).all()
        )
        by_id = {t.id: t for t in leaves}
        for tid, sched in topic_schedules(s, leaves, today).items():
            topic = by_id[tid]
            row = sched | {
                "title": topic.title,
                "path": paths.get(tid, ""),
                "goal_id": g.id,
                "goal_title": g.title,
                "module_index": module_ids.index(topic.module_id) if topic.module_id in module_ids else -1,
            }
            if sched["is_due"]:
                due.append(row)
            elif date.fromisoformat(sched["due"]) <= today + timedelta(days=horizon_days):
                upcoming.append(row)
    from . import quiz  # quiz builds on revision

    with_quiz = quiz.topics_with_quiz(s, [r["topic_id"] for r in [*due, *upcoming]])
    for r in [*due, *upcoming]:
        r["has_quiz"] = r["topic_id"] in with_quiz
    due.sort(key=lambda r: (-r["overdue_days"], r["path"]))
    upcoming.sort(key=lambda r: (r["due"], r["path"]))
    return {"today": today.isoformat(), "ladder_days": list(LADDER), "due": due, "upcoming": upcoming}


def due_count(s: Session, goal: Goal) -> int:
    if goal.status != "active" or goal.paused_at is not None or goal.id is None:
        return 0
    leaves, _ = services._topic_paths(s, goal.id)
    return sum(1 for x in topic_schedules(s, leaves, services.today(s)).values() if x["is_due"])


def _check_topic(s: Session, topic_id: int) -> tuple[Topic, Goal]:
    topic = s.get(Topic, topic_id)
    if topic is None:
        raise DomainError(f"No topic {topic_id}.")
    module = s.get(Module, topic.module_id)
    goal = services.get_goal(s, module.goal_id if module else 0)
    leaves, _ = services._topic_paths(s, goal.id or 0)
    if topic_id not in {t.id for t in leaves}:
        raise DomainError(f"'{topic.title}' is not an atomic topic of a roadmap (it was removed, or it is a section).")
    if goal.status != "active":
        raise DomainError("Revision is for active goals.")
    if goal.paused_at is not None:
        raise DomainError(f"'{goal.title}' is paused. Resume it first.")
    level = services.current_mastery(s, [topic_id])[topic_id]
    if level < Mastery.INTRODUCED:
        raise DomainError(f"'{topic.title}' is not started yet, so there is nothing to revise. Log it first.")
    return topic, goal


def record(
    s: Session,
    topic_id: int,
    body: RevisionIn,
    actor: str,
    block_id: int | None = None,
    day: date | None = None,
) -> tuple[RevisionEvent, dict[str, Any]]:
    """Record a revision. Returns it and the topic's schedule after it."""
    topic, _goal = _check_topic(s, topic_id)
    row = RevisionEvent(
        topic_id=topic_id,
        day=day or services.today(s),
        recall=body.recall.value,
        note=body.note,
        block_id=block_id,
        set_by="you" if actor == "you" else "agent",
    )
    s.add(row)
    s.flush()
    return row, topic_schedules(s, [topic], services.today(s))[topic_id]


def from_log(s: Session, topic_id: int, log_id: int, day: date, note: str) -> RevisionEvent:
    """A log match that leaves a started topic's level as it is counts as a good revision."""
    row = RevisionEvent(topic_id=topic_id, day=day, recall=Recall.GOOD.value, note=note, log_id=log_id)
    s.add(row)
    return row


def last_id(s: Session) -> int:
    return s.exec(select(func.max(RevisionEvent.id))).one() or 0


def undo_spec(ids: list[int]) -> dict[str, Any]:
    return {"kind": "revision", "ids": ids}


def void(s: Session, ids: list[int]) -> int:
    rows = s.exec(select(RevisionEvent).where(col(RevisionEvent.id).in_(ids), col(RevisionEvent.voided_at).is_(None)))
    now = utcnow()
    n = 0
    for row in rows.all():
        row.voided_at = now
        s.add(row)
        n += 1
    s.flush()
    return n


def void_for_log(s: Session, log_id: int, after_id: int) -> int:
    ids = s.exec(
        select(RevisionEvent.id).where(
            RevisionEvent.log_id == log_id, col(RevisionEvent.id) > after_id, col(RevisionEvent.voided_at).is_(None)
        )
    ).all()
    return void(s, [i for i in ids if i is not None])


def count_between(s: Session, topic_ids: list[int], start: date, end: date) -> int:
    if not topic_ids:
        return 0
    rows = s.exec(
        select(RevisionEvent.id).where(
            col(RevisionEvent.topic_id).in_(topic_ids),
            col(RevisionEvent.voided_at).is_(None),
            RevisionEvent.day >= start,
            RevisionEvent.day <= end,
        )
    ).all()
    return len(rows)
