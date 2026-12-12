"""The learner logs a session by hand and sets topic levels themselves.

An agent matching a log is held to rules (confidence, one level per log unless a project shows
it, never lowering), because it reads someone else's words. The learner knows their own
progress: they may set any level, down as well as up. What still holds: topics are leaves of
the goal, each once per log, and mastery stays append-only (undo voids, never deletes).
"""

from datetime import date
from typing import Any

from pydantic import BaseModel, Field
from sqlmodel import Session

from . import checks, focus, services
from .models import EvidenceKind, Mastery, MasteryEvent, utcnow
from .services import DomainError, Text

LEVEL_WORDS = ("not started", "introduced", "practiced", "applied")


class LevelIn(BaseModel):
    topic_id: int
    level: int = Field(ge=0, le=3, description="0 not started, 1 introduced, 2 practiced, 3 applied.")
    evidence_kind: EvidenceKind | None = None
    evidence: Text = ""


class LogIn(BaseModel):
    raw_text: Text = ""
    hours: float | None = Field(default=None, ge=0, le=24)
    day: date | None = None
    levels: list[LevelIn] = Field(default_factory=list)


def _summary(levels: list[LevelIn], paths: dict[int, str]) -> str:
    names = ", ".join(f"{paths.get(x.topic_id, x.topic_id)} → {LEVEL_WORDS[x.level]}" for x in levels)
    return f"Set by hand: {names}"


def set_levels(s: Session, log_id: int, levels: list[LevelIn]) -> dict[str, Any]:
    """Record the learner's own levels for a log. A level equal to the current one is skipped."""
    log = services._get_log(s, log_id)
    leaves, paths = services._topic_paths(s, log.goal_id)
    leaf_ids = {t.id for t in leaves}
    seen: set[int] = set()
    for x in levels:
        if x.topic_id not in leaf_ids:
            raise DomainError(f"Topic {x.topic_id} is not an atomic topic of this goal (sections only group topics).")
        if x.topic_id in seen:
            raise DomainError(f"'{paths[x.topic_id]}' is in the log twice.")
        seen.add(x.topic_id)
    mastery = services.current_mastery(s, list(seen))
    before = services.goal_coverage(s, log.goal_id)
    applied = []
    warnings: list[str] = []
    events: list[MasteryEvent] = []
    topics = {t.id: t for t in leaves}
    for x in levels:
        current = mastery[x.topic_id]
        if x.level == current:
            continue
        warning = checks.level_warning(s, topics[x.topic_id], x.level)
        if warning:
            warnings.append(warning)
        events.append(
            MasteryEvent(
                topic_id=x.topic_id,
                log_id=log.id,
                day=log.day,
                level=Mastery(x.level),
                previous_level=current,
                confidence=1.0,
                evidence=x.evidence.strip() or log.raw_text[:280],
                evidence_kind=x.evidence_kind.value if x.evidence_kind else "",
                learner_confirmed=True,
                set_by="you",
            )
        )
        s.add(events[-1])
        applied.append({"topic_id": x.topic_id, "path": paths[x.topic_id], "from": int(current), "to": x.level})
    s.flush()
    focus.link_events(s, events)
    after = services.goal_coverage(s, log.goal_id)
    if log.coverage_before is None:
        log.coverage_before = before.pct
    log.coverage_after = after.pct
    log.matched_at = utcnow()
    s.add(log)
    services.refresh_snapshots(s, log.goal_id, since=log.day)
    return {
        "log_id": log.id,
        "applied": applied,
        "warnings": warnings,
        "coverage_before": before.pct,
        "coverage_after": after.pct,
    }


def log_by_hand(s: Session, goal_id: int, body: LogIn) -> dict[str, Any]:
    """Store a log in the learner's words, with the levels they set. Words or levels, or both.
    Words alone leave the log waiting, so an agent can still match it."""
    if not body.raw_text.strip() and not body.levels:
        raise DomainError("Write what you did, or pick a topic and its level.")
    text = body.raw_text.strip()
    if not text:
        _, paths = services._topic_paths(s, goal_id)
        text = _summary(body.levels, paths)
    result = services.submit_log(s, goal_id, text, body.hours, body.day)
    if not body.levels:  # words only: it waits for the agent to match, or for the learner to set levels
        return {"day": result["day"], "log_id": result["log_id"], "applied": []}
    applied = set_levels(s, result["log_id"], body.levels)
    return {"day": result["day"], **applied}
