"""Dates: target dates on goals, modules and focuses, and how they fit together.

Every date is optional. A goal's says when the whole roadmap should be done, a module's when that
stage should be, a focus's when that short-term goal should be. Dates are the learner's: an agent
sets them only after the learner agreed (`set_target_dates`), and nothing here ever refuses a
date. What doesn't fit comes back as warnings: a module due after its goal, modules due out of
roadmap order, a date already past, or a module that needs more hours a week than the learner has.

A module is done when its coverage is 100%. Hours left are roadmap hours (estimates weighted by
mastery, like coverage), so they count learning, not time spent. A module's hours a week needed
count the hours left in it and in every module before it, since a roadmap runs in order.
"""

from datetime import date, timedelta
from typing import Any

from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from . import coverage, services
from .models import Focus, FocusStatus, Goal, Module
from .services import DomainError

Day = date  # the fields of ModuleDate and FocusDate are called `date`
SOON_DAYS = 14  # get_overview's `dates` and the `due:` plan candidates look this far ahead


class ModuleDate(BaseModel):
    module_id: int
    date: Day | None = Field(description="The day to finish the module by, or null to clear it.")


class FocusDate(BaseModel):
    focus_id: int
    date: Day | None = Field(description="The day to finish the focus by, or null to clear it.")


class DatesIn(BaseModel):
    """Only what is sent changes. Leave `goal` out to keep the goal's date; send null to clear it."""

    goal: date | None = None
    modules: list[ModuleDate] = Field(default_factory=list)
    focuses: list[FocusDate] = Field(default_factory=list)


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _modules(s: Session, goal_id: int) -> list[Module]:
    return list(
        s.exec(
            select(Module)
            .where(Module.goal_id == goal_id, col(Module.removed).is_(False))
            .order_by(col(Module.position))
        ).all()
    )


# --- setting ----------------------------------------------------------------------------------


def set_dates(s: Session, goal_id: int, body: DatesIn) -> tuple[dict[str, Any], dict[str, Any]]:
    """Set target dates in one go. Returns the goal's timeline (with warnings) and the undo record."""
    goal = services.get_goal(s, goal_id)
    modules = {m.id: m for m in _modules(s, goal_id)}
    focuses: dict[int, Focus] = {}
    for f in body.focuses:
        focus = s.get(Focus, f.focus_id)
        if focus is None or focus.goal_id != goal_id:
            raise DomainError(f"No focus {f.focus_id} on '{goal.title}'.")
        focuses[f.focus_id] = focus
    for m in body.modules:
        if m.module_id not in modules:
            raise DomainError(f"No module {m.module_id} on '{goal.title}' (it may have been removed).")
    if "goal" not in body.model_fields_set and not body.modules and not body.focuses:
        raise DomainError("Send a goal date, module dates or focus dates to set.")

    undo: dict[str, Any] = {"kind": "dates", "goal_id": goal_id, "modules": {}, "focuses": {}}
    if "goal" in body.model_fields_set:
        undo["goal"] = _iso(goal.target_date)
        goal.target_date = body.goal
        s.add(goal)
    for m in body.modules:
        module = modules[m.module_id]
        undo["modules"].setdefault(str(m.module_id), _iso(module.target_date))
        module.target_date = m.date
        s.add(module)
    for f in body.focuses:
        focus = focuses[f.focus_id]
        undo["focuses"].setdefault(str(f.focus_id), _iso(focus.target_date))
        focus.target_date = f.date
        s.add(focus)
    s.flush()
    return timeline(s, goal_id), undo


def restore(s: Session, spec: dict[str, Any]) -> str:
    """Undo a set_dates: every date it changed goes back."""
    goal = s.get(Goal, spec["goal_id"])
    if goal is None:
        raise DomainError("That goal no longer exists.")
    if "goal" in spec:
        goal.target_date = date.fromisoformat(spec["goal"]) if spec["goal"] else None
        s.add(goal)
    for model, key in ((Module, "modules"), (Focus, "focuses")):
        for rid, value in spec[key].items():
            row = s.get(model, int(rid))
            if row is not None:
                row.target_date = date.fromisoformat(value) if value else None
                s.add(row)
    s.flush()
    return f"The dates of '{goal.title}' are back as they were."


def summary(spec: dict[str, Any]) -> str:
    n = len(spec["modules"]) + len(spec["focuses"]) + (1 if "goal" in spec else 0)
    return f"{n} date{'s' if n != 1 else ''}"


# --- reading ----------------------------------------------------------------------------------


def _pace(s: Session, goal: Goal) -> tuple[float | None, date]:
    """Roadmap hours the learner covers a week (their own hours_per_week when set, else their recent
    pace), and the goal's start day."""
    from . import progress  # progress builds on services

    report = progress.progress_report(s, goal.id or 0, days=30)
    pace = report["pace"]
    weekly = goal.hours_per_week or pace["covered_hours_per_week"] or None
    return weekly, date.fromisoformat(report["start_day"])


def _when(days: int) -> str:
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days == -1:
        return "yesterday"
    return f"in {days} days" if days > 0 else f"{-days} days ago"


def timeline(s: Session, goal_id: int) -> dict[str, Any]:
    """A goal's dates against its roadmap: each module with its date, coverage, hours left and
    warnings, what needs a date, and the goal's own warnings."""
    goal = services.get_goal(s, goal_id)
    today = services.today(s)
    modules = _modules(s, goal_id)
    topics = services._leaf_topics(services._goal_topics(s, goal_id))
    mastery = services.current_mastery(s, [t.id for t in topics if t.id is not None])
    weekly, start = _pace(s, goal) if goal.status == "active" else (goal.hours_per_week, today)

    rows: list[dict[str, Any]] = []
    latest: tuple[str, date] | None = None  # the latest date so far, in roadmap order
    left_so_far = 0.0  # hours left in this module and every one before it: modules run in order
    for index, m in enumerate(modules):
        leaves = [t for t in topics if t.module_id == m.id]
        cov = coverage.compute(coverage.TopicState(t.est_hours, mastery[t.id or 0]) for t in leaves)
        left = round(cov.hours_total - cov.hours_covered, 2)
        done = cov.hours_total > 0 and left <= 0
        left_so_far += left
        warnings: list[str] = []
        days_left = needed = None
        if m.target_date is not None:
            days_left = (m.target_date - today).days
            if goal.target_date and m.target_date > goal.target_date:
                warnings.append(f"finishes after the goal's target date ({goal.target_date.isoformat()})")
            if latest is not None and m.target_date < latest[1]:
                warnings.append(f"due before '{latest[0]}', which comes earlier in the roadmap")
            if not done and days_left < 0:
                warnings.append(f"overdue: it was due {_when(days_left)}")
            elif not done:
                needed = round(left_so_far / max(days_left, 1) * 7, 1)
                if weekly and needed > weekly:
                    warnings.append(f"behind: about {needed:g} h/week needed, you cover about {weekly:g}")
            if latest is None or m.target_date >= latest[1]:
                latest = (m.title, m.target_date)
        rows.append(
            {
                "id": m.id,
                "index": index,
                "title": m.title,
                "target_date": _iso(m.target_date),
                "days_left": days_left,
                "coverage_pct": cov.pct,
                "hours_total": cov.hours_total,
                "hours_left": left,
                "done": done,
                "needed_hours_per_week": needed,
                "warnings": warnings,
            }
        )

    goal_warnings: list[str] = []
    if goal.target_date is not None:
        days = (goal.target_date - today).days
        total_left = round(sum(r["hours_left"] for r in rows), 2)
        if total_left > 0 and days < 0:
            goal_warnings.append(f"overdue: it was due {_when(days)}")
        elif total_left > 0 and weekly:
            needed_goal = round(total_left / max(days, 1) * 7, 1)
            if needed_goal > weekly:
                goal_warnings.append(f"behind: about {needed_goal:g} h/week needed, you cover about {weekly:g}")

    focuses = list(
        s.exec(
            select(Focus)
            .where(Focus.goal_id == goal_id, Focus.status == FocusStatus.ACTIVE.value)
            .order_by(col(Focus.id))
        ).all()
    )
    return {
        "goal_id": goal_id,
        "title": goal.title,
        "today": today.isoformat(),
        "start_day": start.isoformat(),
        "target_date": _iso(goal.target_date),
        "hours_per_week": weekly,
        "warnings": goal_warnings,
        "modules": rows,
        "focuses": [{"id": f.id, "title": f.title, "target_date": _iso(f.target_date)} for f in focuses],
        "needs_a_date": needs_a_date(goal, rows, focuses),
    }


def needs_a_date(goal: Goal, rows: list[dict[str, Any]], focuses: list[Focus]) -> list[dict[str, Any]]:
    """The goal (when it has no date), modules not done and active focuses that have no date."""
    out: list[dict[str, Any]] = []
    if goal.target_date is None:
        out.append({"kind": "goal", "id": goal.id, "title": goal.title})
    out += [
        {"kind": "module", "id": r["id"], "title": r["title"]} for r in rows if not r["target_date"] and not r["done"]
    ]
    out += [{"kind": "focus", "id": f.id, "title": f.title} for f in focuses if f.target_date is None]
    return out


def soon(s: Session, days: int = SOON_DAYS) -> dict[str, Any]:
    """For get_overview: dates due within `days` or overdue on running goals, and how many things
    have no date. Done modules and closed focuses are left out."""
    today = services.today(s)
    until = today + timedelta(days=days)
    due: list[dict[str, Any]] = []
    missing = 0
    for goal in services.list_goals(s):
        if goal.status != "active" or goal.paused_at is not None:
            continue
        t = timeline(s, goal.id or 0)
        missing += len(t["needs_a_date"])
        goal_done = bool(t["modules"]) and all(r["done"] for r in t["modules"])
        items = [("goal", goal.id, goal.title, t["target_date"], goal_done)]
        items += [("module", r["id"], r["title"], r["target_date"], r["done"]) for r in t["modules"]]
        items += [("focus", f["id"], f["title"], f["target_date"], None) for f in t["focuses"]]
        for kind, rid, title, iso, done in items:
            if not iso or done is True:
                continue
            day = date.fromisoformat(iso)
            if day <= until:
                due.append(
                    {
                        "kind": kind,
                        "id": rid,
                        "title": title,
                        "goal_id": goal.id,
                        "goal_title": goal.title,
                        "date": iso,
                        "days_left": (day - today).days,
                    }
                )
    due.sort(key=lambda x: (x["date"], x["kind"]))
    return {"due": due, "needs_a_date": missing}


def modules_due_soon(s: Session, goal_id: int, days: int = SOON_DAYS) -> dict[int, tuple[str, int]]:
    """Modules of a goal due within `days` (or overdue) and not done: id -> (title, days left)."""
    today = services.today(s)
    out: dict[int, tuple[str, int]] = {}
    for m in _modules(s, goal_id):
        if m.target_date is not None and (m.target_date - today).days <= days:
            out[m.id or 0] = (m.title, (m.target_date - today).days)
    return out
