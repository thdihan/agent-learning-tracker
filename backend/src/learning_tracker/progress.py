"""Progress over time: daily series, pace against the target date, streaks, module breakdown.

"Covered hours" are the roadmap's estimated hours weighted by mastery (see coverage.py), so pace
is measured in roadmap progress, not time spent. Hours logged are shown next to it as effort.
"""

import math
from datetime import date, timedelta
from typing import Any

from sqlmodel import Session, col, select

from . import services
from .models import CoverageSnapshot, DailyPlan, GoalVersion, LogEntry, Mastery, MasteryEvent, PlanBlock

PACE_WINDOW_DAYS = 28
MIN_PACE_DAYS = 7


def _start_day(s: Session, goal_id: int, today: date) -> date:
    """When the goal started counting: its activation, or an earlier backdated log."""
    activated = s.exec(
        select(GoalVersion.created_at)
        .where(GoalVersion.goal_id == goal_id, GoalVersion.reason == "Roadmap approved by the learner")
        .order_by(col(GoalVersion.id))
    ).first()
    first_log = s.exec(select(LogEntry).where(LogEntry.goal_id == goal_id).order_by(col(LogEntry.day))).first()
    candidates = [d for d in (activated.date() if activated else None, first_log.day if first_log else None) if d]
    return min(candidates + [today])


def _streaks(days: set[date], today: date) -> dict[str, int]:
    current, day = 0, today if today in days else today - timedelta(days=1)
    while day in days:
        current += 1
        day -= timedelta(days=1)
    longest = run = 0
    prev: date | None = None
    for d in sorted(days):
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        longest, prev = max(longest, run), d
    active_28 = sum(1 for d in days if today - timedelta(days=PACE_WINDOW_DAYS) < d <= today)
    return {"current_days": current, "longest_days": longest, "active_days_28": active_28}


def progress_report(s: Session, goal_id: int, days: int = 90) -> dict[str, Any]:
    goal = services.get_goal(s, goal_id)
    tree = services.goal_tree(s, goal_id)
    today = services.today(s)
    start = _start_day(s, goal_id, today)
    first = max(start, today - timedelta(days=max(1, min(days, 3650)) - 1))

    snapshots = {
        snap.day: snap
        for snap in s.exec(
            select(CoverageSnapshot).where(CoverageSnapshot.goal_id == goal_id).order_by(col(CoverageSnapshot.day))
        ).all()
    }

    def covered_on(day: date) -> tuple[float, float]:
        """(coverage %, covered hours) at the end of a day: the latest snapshot up to it."""
        if day >= today:
            return tree["coverage_pct"], tree["hours_covered"]
        known = [d for d in snapshots if d <= day]
        if not known:
            return 0.0, 0.0
        snap = snapshots[max(known)]
        return snap.coverage_pct, snap.hours_covered

    logs = s.exec(select(LogEntry).where(LogEntry.goal_id == goal_id)).all()
    log_hours: dict[date, float] = {}
    log_count: dict[date, int] = {}
    for log in logs:
        log_hours[log.day] = log_hours.get(log.day, 0) + (log.hours or 0)
        log_count[log.day] = log_count.get(log.day, 0) + 1

    planned: dict[date, int] = {}
    done: dict[date, int] = {}
    plans = s.exec(select(DailyPlan).where(DailyPlan.goal_id == goal_id, DailyPlan.day >= first)).all()
    for plan in plans:
        for b in s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id)).all():
            planned[plan.day] = planned.get(plan.day, 0) + b.minutes
            if b.status == "done":
                done[plan.day] = done.get(plan.day, 0) + b.minutes

    series = []
    day = first
    while day <= today:
        pct, covered = covered_on(day)
        series.append(
            {
                "day": day.isoformat(),
                "coverage_pct": pct,
                "hours_covered": covered,
                "hours_logged": round(log_hours.get(day, 0), 2),
                "logs": log_count.get(day, 0),
                "planned_minutes": planned.get(day, 0),
                "done_minutes": done.get(day, 0),
            }
        )
        day += timedelta(days=1)

    # pace: roadmap hours covered per week over the last four weeks (or since the start, at least a week)
    span = max(MIN_PACE_DAYS, min(PACE_WINDOW_DAYS, (today - start).days + 1))
    since = today - timedelta(days=span)
    covered_now = tree["hours_covered"]
    covered_per_week = max(0.0, covered_now - covered_on(since)[1]) / span * 7
    logged_per_week = sum(h for d, h in log_hours.items() if since < d <= today) / span * 7
    remaining = max(0.0, tree["hours_total"] - covered_now)
    projected = (
        today + timedelta(days=math.ceil(remaining / covered_per_week * 7))
        if covered_per_week > 0 and remaining > 0
        else None
    )
    target = goal.target_date
    days_left = (target - today).days if target else None
    needed_per_week = remaining / max(days_left, 1) * 7 if days_left is not None and days_left >= 0 else None
    if tree["hours_total"] > 0 and remaining <= 0:
        status = "done"
    elif not logs:
        status = "no_data"
    elif target is None:
        status = "no_target"
    elif days_left is not None and days_left < 0:
        status = "past_due"
    elif projected is not None and projected <= target:
        status = "on_track"
    else:
        status = "behind"

    # this week
    week_ago = today - timedelta(days=7)
    leaf_ids = [t.id for t in services._leaf_topics(services._goal_topics(s, goal_id)) if t.id is not None]
    moved = s.exec(
        select(MasteryEvent.topic_id).where(
            col(MasteryEvent.topic_id).in_(leaf_ids),
            col(MasteryEvent.voided_at).is_(None),
            MasteryEvent.day > week_ago,
        )
    ).all()

    return {
        "goal_id": goal_id,
        "title": goal.title,
        "status_goal": goal.status,
        "today": today.isoformat(),
        "start_day": start.isoformat(),
        "coverage_pct": tree["coverage_pct"],
        "hours_covered": covered_now,
        "hours_total": tree["hours_total"],
        "series": series,
        "week": {
            "coverage_delta_pct": round(tree["coverage_pct"] - covered_on(week_ago)[0], 2),
            "hours_logged": round(sum(h for d, h in log_hours.items() if week_ago < d <= today), 2),
            "topics_moved": len(set(moved)),
        },
        "pace": {
            "status": status,
            "window_days": span,
            "covered_hours_per_week": round(covered_per_week, 2),
            "logged_hours_per_week": round(logged_per_week, 2),
            "planned_hours_per_week": goal.hours_per_week,
            "remaining_hours": round(remaining, 2),
            "target_date": target.isoformat() if target else None,
            "days_left": days_left,
            "needed_hours_per_week": round(needed_per_week, 2) if needed_per_week is not None else None,
            "projected_finish": projected.isoformat() if projected else None,
        },
        "streak": _streaks(set(log_hours), today),
        "modules": [_module_levels(m) for m in tree["modules"]],
    }


def _module_levels(module: dict[str, Any]) -> dict[str, Any]:
    """Estimated hours of a module's leaf topics at each mastery level."""
    levels = [0.0] * len(Mastery)

    def walk(items: list[dict[str, Any]]) -> None:
        for t in items:
            if t["subtopics"]:
                walk(t["subtopics"])
            else:
                levels[int(t["mastery"])] += t["est_hours"]

    walk(module["topics"])
    return {
        "id": module["id"],
        "title": module["title"],
        "coverage_pct": module["coverage_pct"],
        "hours_by_level": [round(h, 2) for h in levels],
    }
