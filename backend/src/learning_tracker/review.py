"""Weekly review: what moved, what is stuck and what comes next, per goal and week.

Weeks run Monday to Sunday in the learner's time zone. A review has two parts:

- Computed on read, like coverage: figures, Moved, Stuck and Decisions. They come from mastery
  events, item checks, logs, plan blocks, focuses and proposals, so undoing a log updates the
  review by itself.
- Saved (`WeeklyReview`): a summary, up to three next actions and the learner's reflection, plus
  the figures frozen at save time, so next week compares against what was true then.

Evidence rules (they keep a review from claiming more than the logs show):

- Only dated mastery events and item checks that are not voided count as progress (Moved).
- A ticked plan block is effort, not progress; an edit to a topic is neither.
- A log not matched yet is reported as waiting, never as progress.
- With no earlier saved review, the review is a first snapshot and makes no comparison.

Agents must write a summary and one to three next actions, and need `replace=true` to overwrite a
saved review; the learner may leave either empty and edits directly. Next actions may name only
live atomic topics of the goal, for both.
"""

from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from . import checks, quiz, revision, services
from .models import (
    BlockStatus,
    DailyPlan,
    Focus,
    FocusItem,
    FocusStatus,
    Goal,
    ItemCheck,
    LogEntry,
    Mastery,
    MasteryEvent,
    Module,
    PlanBlock,
    Suggestion,
    SuggestionStatus,
    WeeklyReview,
    utcnow,
)
from .services import DomainError, Text

MAX_ACTIONS = 3
STUCK_AFTER_DAYS = services.STUCK_AFTER_DAYS
OVERDUE_STUCK_DAYS = 7  # a revision overdue longer than this is listed under Stuck


class NextAction(BaseModel):
    text: Text = Field(min_length=1, max_length=300, description="One concrete action for the coming week.")
    topic_id: int | None = Field(default=None, description="The atomic topic it is about, if any.")


class ReviewIn(BaseModel):
    summary: Text = Field(default="", max_length=2000, description="2 to 4 sentences on the week.")
    next_actions: list[NextAction] = Field(default_factory=list, max_length=MAX_ACTIONS)
    reflection: Text = Field(default="", max_length=4000, description="The learner's own words.")


def week_start(day: date) -> date:
    """The Monday of the week a day falls in."""
    return day - timedelta(days=day.weekday())


def _level(value: int) -> str:
    return Mastery(value).name.lower().replace("_", " ")


def _saved(s: Session, goal_id: int, start: date) -> WeeklyReview | None:
    return s.exec(select(WeeklyReview).where(WeeklyReview.goal_id == goal_id, WeeklyReview.week_start == start)).first()


def _previous(s: Session, goal_id: int, start: date) -> WeeklyReview | None:
    query = (
        select(WeeklyReview)
        .where(WeeklyReview.goal_id == goal_id, WeeklyReview.week_start < start)
        .order_by(col(WeeklyReview.week_start).desc())
    )
    return s.exec(query).first()


def _has_activity(s: Session, goal_id: int, start: date, end: date) -> bool:
    logs = select(LogEntry.id).where(LogEntry.goal_id == goal_id, LogEntry.day >= start, LogEntry.day <= end)
    if s.exec(logs).first() is not None:
        return True
    plans = select(DailyPlan.id).where(DailyPlan.goal_id == goal_id, DailyPlan.day >= start, DailyPlan.day <= end)
    return s.exec(plans).first() is not None


def default_week(s: Session, goal_id: int) -> date:
    """Last week while it has activity and no saved review yet, otherwise this week."""
    this_week = week_start(services.today(s))
    last_week = this_week - timedelta(days=7)
    if _saved(s, goal_id, last_week) is None and _has_activity(s, goal_id, last_week, this_week - timedelta(days=1)):
        return last_week
    return this_week


def is_due(s: Session, goal: Goal) -> bool:
    """True when last week had activity on an active goal and nobody reviewed it."""
    if goal.status != "active" or goal.id is None:
        return False
    last_week = week_start(services.today(s)) - timedelta(days=7)
    return _saved(s, goal.id, last_week) is None and _has_activity(s, goal.id, last_week, last_week + timedelta(days=6))


def _check_week(s: Session, goal: Goal, start: date) -> None:
    if goal.status != "active":
        raise DomainError("Weekly reviews are for active goals. Approve and activate the roadmap first.")
    if start > week_start(services.today(s)):
        raise DomainError("That week has not started yet: review this week or an earlier one.")


def compute(s: Session, goal_id: int, start: date) -> dict[str, Any]:
    """The computed part of a review: figures, Moved, Stuck and Decisions."""
    goal = services.get_goal(s, goal_id)
    today = services.today(s)
    end = start + timedelta(days=6)
    upto = min(end, today)
    leaves, paths = services._topic_paths(s, goal_id)
    by_id = {t.id: t for t in leaves if t.id is not None}
    ids = list(by_id)
    module_ids = list(
        s.exec(
            select(Module.id)
            .where(Module.goal_id == goal_id, col(Module.removed).is_(False))
            .order_by(col(Module.position))
        ).all()
    )

    def line(topic_id: int) -> int:
        module_id = by_id[topic_id].module_id
        return module_ids.index(module_id) if module_id in module_ids else -1

    # --- Moved: dated, non-voided mastery events in the week, grouped per topic
    events = s.exec(
        select(MasteryEvent)
        .where(
            col(MasteryEvent.topic_id).in_(ids),
            col(MasteryEvent.voided_at).is_(None),
            MasteryEvent.day >= start,
            MasteryEvent.day <= end,
        )
        .order_by(col(MasteryEvent.day), col(MasteryEvent.id))
    ).all()
    focus_of_event: dict[int, str] = {}
    event_ids = [e.id for e in events if e.id is not None]
    if event_ids:
        rows = s.exec(
            select(FocusItem.event_id, Focus.title)
            .join(Focus, col(Focus.id) == FocusItem.focus_id)
            .where(col(FocusItem.event_id).in_(event_ids))
        ).all()
        focus_of_event = {eid: title for eid, title in rows if eid is not None}
    moved: dict[int, dict[str, Any]] = {}
    for ev in events:
        entry = moved.setdefault(
            ev.topic_id,
            {
                "topic_id": ev.topic_id,
                "title": by_id[ev.topic_id].title,
                "path": paths.get(ev.topic_id, ""),
                "module_index": line(ev.topic_id),
                "from_level": int(ev.previous_level),
                "to_level": int(ev.level),
                "evidence": [],
                "log_ids": [],
                "focus": None,
                "concepts_done": [],
                "outcomes_done": [],
            },
        )
        entry["to_level"] = int(ev.level)
        if ev.evidence_kind and ev.evidence_kind not in entry["evidence"]:
            entry["evidence"].append(ev.evidence_kind)
        if ev.log_id is not None and ev.log_id not in entry["log_ids"]:
            entry["log_ids"].append(ev.log_id)
        if ev.set_by == "you" and "set by you" not in entry["evidence"]:
            entry["evidence"].append("set by you")
        if ev.id in focus_of_event:
            entry["focus"] = focus_of_event[ev.id]

    # concepts and outcomes marked done in the week that are still done now
    marked = s.exec(
        select(ItemCheck).where(
            col(ItemCheck.topic_id).in_(ids),
            col(ItemCheck.voided_at).is_(None),
            col(ItemCheck.done).is_(True),
            ItemCheck.day >= start,
            ItemCheck.day <= end,
        )
    ).all()
    state = checks.current(s, sorted({m.topic_id for m in marked}))
    items_done = 0
    for m in marked:
        topic = by_id[m.topic_id]
        current_items = {checks.norm(x): x for x in (topic.concepts if m.kind == "concept" else topic.outcomes)}
        key = checks.norm(m.item)
        if key not in current_items or not state[m.topic_id].get((m.kind, key), False):
            continue
        entry = moved.setdefault(
            m.topic_id,
            {
                "topic_id": m.topic_id,
                "title": topic.title,
                "path": paths.get(m.topic_id, ""),
                "module_index": line(m.topic_id),
                "from_level": None,
                "to_level": None,
                "evidence": [],
                "log_ids": [],
                "focus": None,
                "concepts_done": [],
                "outcomes_done": [],
            },
        )
        bucket = entry["concepts_done" if m.kind == "concept" else "outcomes_done"]
        text = services.clean_text(current_items[key])
        if text not in bucket:
            bucket.append(text)
            items_done += 1
    for entry in moved.values():
        for key in ("from_level", "to_level"):
            entry[f"{key}_name"] = _level(entry[key]) if entry[key] is not None else None

    # --- Stuck
    level_at_end = services.current_mastery(s, ids, as_of=upto)
    last_day: dict[int, date] = {}
    for ev in s.exec(
        select(MasteryEvent).where(
            col(MasteryEvent.topic_id).in_(ids), col(MasteryEvent.voided_at).is_(None), MasteryEvent.day <= upto
        )
    ).all():
        last_day[ev.topic_id] = max(last_day.get(ev.topic_id, ev.day), ev.day)
    stuck_topics = [
        {
            "topic_id": tid,
            "title": by_id[tid].title,
            "path": paths.get(tid, ""),
            "module_index": line(tid),
            "level": int(level_at_end[tid]),
            "days": (upto - last_day[tid]).days,
        }
        for tid in ids
        if level_at_end[tid] == Mastery.INTRODUCED
        and tid in last_day
        and (upto - last_day[tid]).days >= STUCK_AFTER_DAYS
    ]

    plans = s.exec(
        select(DailyPlan).where(DailyPlan.goal_id == goal_id, DailyPlan.day >= start, DailyPlan.day <= end)
    ).all()
    planned_minutes = done_minutes = 0
    skipped: list[dict[str, Any]] = []
    for plan in sorted(plans, key=lambda p: p.day):
        blocks = s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id).order_by(col(PlanBlock.position))).all()
        for b in blocks:
            planned_minutes += b.minutes
            if b.status == BlockStatus.DONE:
                done_minutes += b.minutes
            elif b.status == BlockStatus.SKIPPED:
                skipped.append(
                    {
                        "day": plan.day.isoformat(),
                        "block_id": b.id,
                        "title": b.title or (by_id[b.topic_id].title if b.topic_id in by_id else ""),
                        "minutes": b.minutes,
                        "note": b.note,
                    }
                )

    logs = s.exec(select(LogEntry).where(LogEntry.goal_id == goal_id, LogEntry.day >= start, LogEntry.day <= end)).all()
    unmatched = [
        {"log_id": log.id, "day": log.day.isoformat(), "text": services.clean_text(log.raw_text)[:200]}
        for log in sorted(logs, key=lambda x: x.day)
        if log.matched_at is None
    ]

    quiet_focuses: list[dict[str, Any]] = []
    for f in s.exec(select(Focus).where(Focus.goal_id == goal_id, Focus.status == FocusStatus.ACTIVE.value)).all():
        if f.created_at.date() > end:
            continue
        items = s.exec(select(FocusItem).where(FocusItem.focus_id == f.id)).all()
        item_events = [i.event_id for i in items if i.event_id is not None]
        finished = (
            s.exec(
                select(MasteryEvent.id).where(
                    col(MasteryEvent.id).in_(item_events),
                    col(MasteryEvent.voided_at).is_(None),
                    MasteryEvent.day >= start,
                    MasteryEvent.day <= end,
                )
            ).first()
            if item_events
            else None
        )
        open_items = [i for i in items if i.event_id is None]
        if finished is None and open_items:
            quiet_focuses.append({"focus_id": f.id, "title": f.title, "open": len(open_items)})

    # topics whose revision is more than a week overdue at the end of the week
    schedules = revision.topic_schedules(s, list(by_id.values()), upto)
    stuck_ids = {t["topic_id"] for t in stuck_topics}
    overdue = sorted(
        (
            {
                "topic_id": tid,
                "title": by_id[tid].title,
                "path": paths.get(tid, ""),
                "module_index": line(tid),
                "level": sched["level"],
                "overdue_days": sched["overdue_days"],
            }
            for tid, sched in schedules.items()
            if sched["overdue_days"] > OVERDUE_STUCK_DAYS and tid not in stuck_ids
        ),
        key=lambda x: -x["overdue_days"],
    )

    # --- Decisions
    proposals = s.exec(
        select(Suggestion).where(Suggestion.goal_id == goal_id, Suggestion.status == SuggestionStatus.PROPOSED)
    ).all()
    from . import progress  # progress builds on services

    pace = progress.progress_report(s, goal_id, days=7)["pace"]

    # --- Figures
    quizzes = quiz.week_figures(s, ids, start, end)
    cov_start = services.goal_coverage(s, goal_id, as_of=start - timedelta(days=1))
    cov_end = services.goal_coverage(s, goal_id, as_of=upto)
    figures = {
        "coverage_start_pct": round(cov_start.pct, 2),
        "coverage_end_pct": round(cov_end.pct, 2),
        "coverage_gain_pct": round(cov_end.pct - cov_start.pct, 2),
        "hours_covered_gain": round(cov_end.hours_covered - cov_start.hours_covered, 2),
        "hours_logged": round(sum(log.hours or 0 for log in logs), 2),
        "logs": len(logs),
        "active_days": len({log.day for log in logs}),
        "planned_minutes": planned_minutes,
        "done_minutes": done_minutes,
        "topics_moved": sum(1 for m in moved.values() if m["to_level"] is not None),
        "items_done": items_done,
        "stuck_topic_ids": [t["topic_id"] for t in stuck_topics],
        "revisions": revision.count_between(s, ids, start, end),
        "quizzes": quizzes["taken"],
        "quiz_avg_pct": quizzes["avg_pct"],
        "pace_status": pace["status"],
    }
    return {
        "goal_id": goal_id,
        "goal_title": goal.title,
        "week_start": start.isoformat(),
        "week_end": end.isoformat(),
        "current_week": start == week_start(today),
        "figures": figures,
        "moved": sorted(moved.values(), key=lambda m: (m["to_level"] is None, m["path"])),
        "stuck": {
            "topics": stuck_topics,
            "skipped_blocks": skipped,
            "unmatched_logs": unmatched,
            "quiet_focuses": quiet_focuses,
            "overdue_revisions": overdue,
        },
        "decisions": {
            "proposals": [{"id": p.id, "title": p.title, "type": p.type.value} for p in proposals],
            "pace": {
                "status": pace["status"],
                "target_date": pace["target_date"],
                "projected_finish": pace["projected_finish"],
                "needed_hours_per_week": pace["needed_hours_per_week"],
            },
            "behind": pace["status"] in ("behind", "past_due"),
        },
    }


COMPARED = (
    "coverage_gain_pct",
    "hours_covered_gain",
    "hours_logged",
    "active_days",
    "topics_moved",
    "items_done",
    "revisions",
    "quizzes",
)


def review_dict(s: Session, goal_id: int, week: date | None = None) -> dict[str, Any]:
    """A whole review: the computed part, the saved part (if any) and the comparison with the
    previous saved review, or `first_snapshot` when there is none."""
    goal = services.get_goal(s, goal_id)
    start = week_start(week) if week is not None else default_week(s, goal_id)
    _check_week(s, goal, start)
    out = compute(s, goal_id, start)
    saved = _saved(s, goal_id, start)
    previous = _previous(s, goal_id, start)
    out["saved"] = (
        {
            "summary": saved.summary,
            "next_actions": saved.next_actions,
            "reflection": saved.reflection,
            "created_by": saved.created_by,
            "updated_at": saved.updated_at.isoformat(),
            "figures": saved.figures,
        }
        if saved is not None
        else None
    )
    out["first_snapshot"] = previous is None
    if previous is None:
        out["previous"] = None
        out["comparison"] = None
    else:
        before = previous.figures
        now = out["figures"]
        out["previous"] = {"week_start": previous.week_start.isoformat(), "figures": before}
        out["comparison"] = {
            k: round(float(now[k]) - float(before[k]), 2) for k in COMPARED if k in before and k in now
        }
        still = set(before.get("stuck_topic_ids", []))
        for t in out["stuck"]["topics"]:
            t["still_stuck"] = t["topic_id"] in still
    for t in out["stuck"]["topics"]:
        t.setdefault("still_stuck", False)
    out["is_due"] = is_due(s, goal)
    return out


def before(s: Session, goal_id: int, week: date) -> dict[str, Any]:
    """Undo record for a save: the review as it was (None when there was none)."""
    start = week_start(week)
    row = _saved(s, goal_id, start)
    previous = None
    if row is not None:
        previous = row.model_dump(mode="json", exclude={"id", "goal_id", "week_start", "created_at", "updated_at"})
    return {"kind": "review", "goal_id": goal_id, "week_start": start.isoformat(), "previous": previous}


def save(
    s: Session, goal_id: int, week: date, body: ReviewIn, actor: str, replace: bool = False
) -> tuple[WeeklyReview, list[str]]:
    """Save the written part of a review. Returns the row and warnings for the learner."""
    goal = services.get_goal(s, goal_id)
    start = week_start(week)
    _check_week(s, goal, start)
    leaves, _paths = services._topic_paths(s, goal_id)
    live = {t.id for t in leaves}
    problems = [
        f"Next action '{a.text}' names topic {a.topic_id}, which is not an atomic topic of this roadmap."
        for a in body.next_actions
        if a.topic_id is not None and a.topic_id not in live
    ]
    warnings: list[str] = []
    gaps: list[str] = []
    if not body.summary.strip():
        gaps.append("The review has no summary.")
    if not body.next_actions:
        gaps.append("The review has no next actions.")
    row = _saved(s, goal_id, start)
    if actor == "agent":
        problems += gaps
        if row is not None and not replace:
            problems.append(
                f"The week of {start.isoformat()} already has a review. Show it to the learner; replace it "
                "with replace=true only after they agree."
            )
    else:
        warnings += gaps
    if problems:
        raise DomainError("Review not saved:\n- " + "\n- ".join(problems))

    figures = compute(s, goal_id, start)["figures"]
    if row is None:
        row = WeeklyReview(goal_id=goal_id, week_start=start, created_by=actor)
    row.figures = figures
    row.summary = body.summary
    row.next_actions = [a.model_dump() for a in body.next_actions]
    if actor != "agent":
        row.reflection = body.reflection
    row.created_by = "you" if actor == "you" else "agent"  # who wrote it last
    row.updated_at = utcnow()
    s.add(row)
    s.flush()
    return row, warnings


def restore(s: Session, spec: dict[str, Any]) -> str:
    """Undo a save: put the earlier review back, or remove the new one."""
    start = date.fromisoformat(spec["week_start"])
    row = _saved(s, spec["goal_id"], start)
    previous = spec.get("previous")
    if previous is None:
        if row is not None:
            s.delete(row)
            s.flush()
        return f"Removed the review of the week of {start.isoformat()}."
    if row is None:
        row = WeeklyReview(goal_id=spec["goal_id"], week_start=start)
    for key, value in previous.items():
        setattr(row, key, value)
    row.updated_at = utcnow()
    s.add(row)
    return f"Restored the earlier review of the week of {start.isoformat()}."


def delete_for_goal(s: Session, goal_id: int) -> int:
    rows = s.exec(select(WeeklyReview).where(WeeklyReview.goal_id == goal_id)).all()
    for row in rows:
        s.delete(row)
    s.flush()
    return len(rows)
