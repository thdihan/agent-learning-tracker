"""Re-plan when behind: ways back to a goal's target date, worked out on read and never stored.

Two options, side by side:

- Move the date: the projected finish at the current pace, rounded up to a Sunday. With no pace
  yet, the remaining roadmap hours at the goal's hours a week (or the learner's day budget x 7).
- Cut topics: not-started topics from the end of the roadmap (latest module first) until what is
  left fits the weeks to the target at the current pace. A topic that is started (any mastery or
  ticked item), waiting in an open focus, or a prerequisite of another live topic is never cut.

Agents offer these through a proposal (`propose_goal_change` kind `replan`, ops `set_target_date`
and `remove_topic`). The learner applies them by hand (`apply_by_hand`): one roadmap edit with a
whole-roadmap snapshot undo, like any edit of theirs.
"""

import math
from datetime import date, timedelta
from typing import Any

from sqlmodel import Session, select

from . import coverage, editing, progress, services
from .models import Mastery, Suggestion, SuggestionStatus, SuggestionType, Topic, utcnow
from .services import DomainError

BEHIND = ("behind", "past_due")
QUIET_DAYS = 7  # after the learner rejects a re-plan, agents wait this long before offering again


def _next_sunday(d: date) -> date:
    return d + timedelta(days=(6 - d.weekday()) % 7)


def _weekly_hours(s: Session, goal_id: int, pace: dict[str, Any]) -> tuple[float, str]:
    """The pace to plan with: hours covered a week, else the goal's hours a week, else the day budget."""
    if pace["covered_hours_per_week"] > 0:
        return pace["covered_hours_per_week"], "your pace over the last weeks"
    goal = services.get_goal(s, goal_id)
    if goal.hours_per_week:
        return goal.hours_per_week, "the goal's hours a week"
    return services.get_profile(s).default_hours * 7, "your daily hours"


def _sentence(pace: dict[str, Any], per_week: float) -> str:
    target, left = pace["target_date"], pace["remaining_hours"]
    if pace["status"] == "past_due":
        return f"The target date {target} has passed with {left:g} h of the roadmap left."
    if pace["projected_finish"]:
        return (
            f"At {per_week:g} h a week you would finish around {pace['projected_finish']}, after your target of "
            f"{target}; keeping the date takes about {pace['needed_hours_per_week']:g} h a week."
        )
    return f"{left:g} h are left before {target}, about {pace['needed_hours_per_week']:g} h a week."


def options(s: Session, goal_id: int) -> dict[str, Any]:
    """Both ways back for a goal: move the date and cut topics, with the coverage impact."""
    goal = services.get_goal(s, goal_id)
    report = progress.progress_report(s, goal_id, days=7)
    pace = report["pace"]
    today = services.today(s)
    behind = pace["status"] in BEHIND
    per_week, per_week_from = _weekly_hours(s, goal_id, pace)
    remaining = pace["remaining_hours"]
    out: dict[str, Any] = {
        "goal_id": goal_id,
        "title": goal.title,
        "status": pace["status"],
        "behind": behind,
        "target_date": pace["target_date"],
        "remaining_hours": remaining,
        "hours_per_week": round(per_week, 2),
        "hours_per_week_from": per_week_from,
        "needed_hours_per_week": pace["needed_hours_per_week"],
        "projected_finish": pace["projected_finish"],
        "sentence": _sentence(pace, round(per_week, 2)) if behind else "",
        "offer": replan_offer(s, goal_id, pace["status"]),
    }
    if not behind:
        out["move_date"] = out["cut_topics"] = None
        return out

    # move the date
    if per_week > 0:
        finish = today + timedelta(days=max(1, math.ceil(remaining * 7 / per_week)))
        new_target = _next_sunday(finish)
        out["move_date"] = {
            "possible": True,
            "new_target": new_target.isoformat(),
            "weeks_later": round((new_target - (goal.target_date or today)).days / 7, 1),
            "keep_date_hours_per_week": pace["needed_hours_per_week"],
        }
    else:
        out["move_date"] = {
            "possible": False,
            "reason": "Set hours a week on the goal first, so a date can be worked out.",
        }

    out["cut_topics"] = _cuts(s, goal_id, pace, per_week)
    return out


def _cuts(s: Session, goal_id: int, pace: dict[str, Any], per_week: float) -> dict[str, Any]:
    days_left = pace["days_left"]
    if days_left is None or days_left <= 0:
        return {"possible": False, "reason": "The target date has passed, so no cut makes it fit. Move the date."}
    capacity = per_week * days_left / 7
    over = pace["remaining_hours"] - capacity

    tree = services.goal_tree(s, goal_id)
    live = services._live(services._goal_topics(s, goal_id))
    prereqs = {p for t in live for p in t.prerequisite_ids}
    leaves: list[tuple[dict[str, Any], str, int]] = [
        (leaf, m["title"], i) for i, m in enumerate(tree["modules"]) for leaf in services.tree_leaves(m["topics"])
    ]

    def protected(leaf: dict[str, Any]) -> str:
        if leaf["mastery"] > Mastery.NOT_STARTED or leaf["items"]["concepts_done"] or leaf["items"]["outcomes_done"]:
            return "started"
        if leaf["focus"]:
            return "in a focus"
        if leaf["id"] in prereqs:
            return "a prerequisite"
        return ""

    cut: list[dict[str, Any]] = []
    saved = 0.0
    for leaf, module_title, module_index in reversed(leaves):
        if saved >= over or len(cut) >= len(leaves) - 1:
            break
        if protected(leaf):
            continue
        cut.append(
            {
                "id": leaf["id"],
                "title": leaf["title"],
                "module": module_title,
                "module_index": module_index,
                "est_hours": leaf["est_hours"],
            }
        )
        saved += leaf["est_hours"]

    cut_ids = {c["id"] for c in cut}
    kept = [
        coverage.TopicState(leaf["est_hours"], Mastery(leaf["mastery"]))
        for leaf, _, _ in leaves
        if leaf["id"] not in cut_ids
    ]
    after = coverage.compute(kept) if kept else None
    fits = saved >= over
    result: dict[str, Any] = {
        "possible": bool(cut),
        "fits": fits,
        "topics": list(reversed(cut)),
        "hours_saved": round(saved, 2),
        "hours_over": round(max(0.0, over), 2),
        "coverage_before": tree["coverage_pct"],
        "coverage_after": after.pct if after else tree["coverage_pct"],
        "hours_total_after": after.hours_total if after else tree["hours_total"],
        "protected": sum(1 for leaf, _, _ in leaves if protected(leaf)),
    }
    if not cut:
        result["reason"] = "Every topic left is started, in a focus or a prerequisite, so there is nothing to cut."
    elif not fits:
        result["reason"] = (
            f"Cutting every topic that can go saves {saved:g} h of the {over:g} h needed; move the date as well."
        )
    return result


def replan_offer(s: Session, goal_id: int, status: str | None = None) -> bool:
    """True while a goal is behind, no re-plan proposal waits, and none was rejected in the last week."""
    if status is None:
        status = progress.progress_report(s, goal_id, days=1)["pace"]["status"]
    if status not in BEHIND:
        return False
    rows = s.exec(
        select(Suggestion).where(Suggestion.goal_id == goal_id, Suggestion.type == SuggestionType.REPLAN)
    ).all()
    if any(p.status == SuggestionStatus.PROPOSED for p in rows):
        return False
    since = (utcnow() - timedelta(days=QUIET_DAYS)).replace(tzinfo=None)
    return not any(
        p.status == SuggestionStatus.REJECTED
        and p.resolved_at is not None
        and p.resolved_at.replace(tzinfo=None) > since
        for p in rows
    )


# --- by hand ----------------------------------------------------------------------------------


def apply_by_hand(
    s: Session, goal_id: int, target_date: date | None, set_date: bool, cut_topic_ids: list[int]
) -> tuple[dict[str, Any], list[str]]:
    """The learner re-plans: move the date and/or remove topics, as one roadmap edit.

    Returns what changed (lines) and warnings: cutting a started topic is the learner's call."""
    goal = services.get_goal(s, goal_id)
    if goal.status != "active":
        raise DomainError("Re-plan works on an active goal; edit a draft directly.")
    if not set_date and not cut_topic_ids:
        raise DomainError("Pick a new date or topics to cut.")
    lines: list[str] = []
    warnings: list[str] = []
    if set_date:
        if target_date is not None and target_date <= services.today(s):
            raise DomainError("Pick a target date in the future.")
        old = goal.target_date.isoformat() if goal.target_date else "none"
        goal.target_date = target_date
        s.add(goal)
        lines.append(f"target date {old} → {target_date.isoformat() if target_date else 'none'}")
    if cut_topic_ids:
        live = services._live(services._goal_topics(s, goal_id))
        leaves = {t.id: t for t in live if t.kind != "section"}
        unknown = [i for i in cut_topic_ids if i not in leaves]
        if unknown:
            raise DomainError(f"No topic {unknown[0]} on '{goal.title}' (it may have been removed).")
        if len(set(cut_topic_ids)) >= len(leaves):
            raise DomainError("An active roadmap needs at least one topic. Keep at least one.")
        mastery = services.current_mastery(s, list(cut_topic_ids))
        for tid in dict.fromkeys(cut_topic_ids):
            topic: Topic = leaves[tid]
            if mastery[tid] > Mastery.NOT_STARTED:
                warnings.append(f"'{topic.title}' was started; its history is kept.")
            topic.removed = True
            s.add(topic)
        hours = sum(leaves[t].est_hours for t in set(cut_topic_ids))
        lines.append(f"cut {len(set(cut_topic_ids))} topics ({hours:g} h)")
    s.flush()
    editing._bump(s, goal, "re-planned: " + "; ".join(lines))
    return {"goal_id": goal_id, "changes": lines, "warnings": warnings}, warnings
