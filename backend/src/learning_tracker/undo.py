"""Undo the last action, one step at a time.

Each write tool passes `undo=...` to services.record_action: a small record of what it needs to
put things back (the state before, or the ids it created). undo_last_action reverses the newest
action not yet undone, so repeated calls step back through history. Some actions cannot be
undone (an approved roadmap change becomes a goal version; propose the reverse change instead):
they record {"kind": "none", "reason": ...}, and undo stops at them rather than skipping past.

Mastery stays append-only: undoing a log's matches voids its events (MasteryEvent.voided_at)
instead of deleting them.
"""

from datetime import date, datetime
from typing import Any

from sqlmodel import Session, col, func, select

from . import checks, revision, services
from . import notes as notes_svc
from .models import (
    ActionLog,
    BlockStatus,
    CoverageSnapshot,
    DailyPlan,
    Goal,
    GoalVersion,
    ItemCheck,
    LearnerProfile,
    LogEntry,
    MasteryEvent,
    Module,
    NoteSheet,
    PlanBlock,
    PlanMode,
    Resource,
    ResourceChunk,
    RevisionEvent,
    Suggestion,
    SuggestionStatus,
    Topic,
    utcnow,
)
from .notes_repo import NotesRepo
from .services import DomainError

UNDO_TOOL = "undo_last_action"


def none(reason: str) -> dict[str, Any]:
    return {"kind": "none", "reason": reason}


# --- capturing state before a change ---------------------------------------------------


def profile_before(s: Session, changes: services.ProfileIn) -> dict[str, Any]:
    profile = services.get_profile(s)
    keys = changes.model_dump(exclude_none=True).keys()
    return {"kind": "profile", "before": {k: getattr(profile, k) for k in keys}}


def plan_before(s: Session, goal_id: int, day: date | None) -> dict[str, Any]:
    """The plan a create_daily_plan call will replace, if any (call before it runs)."""
    day = day or services.today(s)
    plan = s.exec(select(DailyPlan).where(DailyPlan.goal_id == goal_id, DailyPlan.day == day)).first()
    previous = None
    if plan is not None:
        blocks = s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id).order_by(col(PlanBlock.position))).all()
        previous = {
            "hours": plan.hours,
            "window": plan.window,
            "mode": plan.mode.value,
            "level": plan.level,
            "summary": plan.summary,
            "blocks": [b.model_dump(mode="json", exclude={"id", "plan_id"}) for b in blocks],
        }
    return {"kind": "plan", "goal_id": goal_id, "day": day.isoformat(), "previous": previous}


def block_before(s: Session, block_id: int) -> dict[str, Any] | None:
    block = s.get(PlanBlock, block_id)
    if block is None:
        return None  # the tool will refuse anyway
    return {
        "kind": "block",
        "block_id": block_id,
        "status": block.status,
        "note": block.note,
        "completed_at": block.completed_at.isoformat() if block.completed_at else None,
    }


def log_matches_before(s: Session, log_id: int) -> dict[str, Any]:
    log = s.get(LogEntry, log_id)
    last_event = s.exec(select(func.max(MasteryEvent.id))).one() or 0
    return {
        "kind": "matches",
        "log_id": log_id,
        "after_event": last_event,
        "after_check": checks.last_id(s),
        "after_revision": revision.last_id(s),
        "matched_at": log.matched_at.isoformat() if log and log.matched_at else None,
        "coverage_before": log.coverage_before if log else None,
        "coverage_after": log.coverage_after if log else None,
    }


def resource_before(s: Session, location: str) -> dict[str, Any] | None:
    """None when the location is new (filled in after the save); a refresh cannot be undone."""
    if location and s.exec(select(Resource).where(Resource.location == location)).first() is not None:
        return none("Reading a source again replaced its earlier text. Ingest it again if needed.")
    return None


def links_before(s: Session, resource_ids: list[int]) -> dict[str, Any]:
    previous = {str(rid): r.goal_id for rid in resource_ids if (r := s.get(Resource, rid)) is not None}
    return {"kind": "links", "previous": previous}


def structure_before(s: Session, goal_id: int) -> dict[str, Any]:
    """A draft goal's modules and topics in set_goal_structure's own input shape."""
    previous = [m.model_dump(mode="json") for m in services.stored_modules(s, goal_id)]
    return {"kind": "structure", "goal_id": goal_id, "previous": previous}


def resolution(proposal: Suggestion) -> dict[str, Any]:
    if proposal.status == SuggestionStatus.REJECTED:
        return {"kind": "rejection", "proposal_id": proposal.id}
    return none(
        f"Approving made goal version {proposal.goal_version}. Propose the reverse change for the learner to approve."
    )


def notes_change(before_head: str, after_sha: str, topic_id: int) -> dict[str, Any]:
    if before_head == after_sha:
        return none("Nothing changed in the notes.")
    return {"kind": "notes", "commit": after_sha, "topic_id": topic_id}


# --- reversing ---------------------------------------------------------------------------


def _target(s: Session) -> ActionLog | None:
    return s.exec(
        select(ActionLog)
        .where(col(ActionLog.undone_at).is_(None), ActionLog.tool != UNDO_TOOL)
        .order_by(col(ActionLog.id).desc())
    ).first()


def _spec(action: ActionLog) -> dict[str, Any]:
    spec = action.payload.get("undo")
    if not isinstance(spec, dict):
        return none("This action was recorded without undo information (before undo existed, or it cannot be undone).")
    return spec


def action_dict(action: ActionLog) -> dict[str, Any]:
    """An action for agents and the dashboard: the undo record is replaced by whether it can be undone."""
    spec = action.payload.get("undo")
    return {
        "id": action.id,
        "tool": action.tool,
        "summary": action.summary,
        "actor": action.actor,
        "payload": {k: v for k, v in action.payload.items() if k != "undo"},
        "created_at": action.created_at.isoformat(),
        "undone_at": action.undone_at.isoformat() if action.undone_at else None,
        "undoable": isinstance(spec, dict) and spec.get("kind") != "none" and action.undone_at is None,
    }


def preview(s: Session) -> dict[str, Any]:
    action = _target(s)
    if action is None:
        return {"action": None, "undoable": False, "reason": "There is nothing to undo."}
    spec = _spec(action)
    out = {
        "action": {
            "id": action.id,
            "tool": action.tool,
            "summary": action.summary,
            "actor": action.actor,
            "at": action.created_at.isoformat(),
        },
        "undoable": spec.get("kind") != "none",
    }
    if spec.get("kind") == "none":
        out["reason"] = spec.get("reason", "")
    return out


def undo_last(s: Session, repo: NotesRepo) -> dict[str, Any]:
    """Reverse the newest action not yet undone. Raises DomainError (changing nothing) if it can't."""
    action = _target(s)
    if action is None:
        raise DomainError("There is nothing to undo.")
    spec = _spec(action)
    kind = spec.get("kind")
    handler = _HANDLERS.get(str(kind))
    if handler is None:
        raise DomainError(f"'{action.summary}' cannot be undone: {spec.get('reason', 'unknown action')}")
    result = handler(s, repo, spec)
    action.undone_at = utcnow()
    s.add(action)
    return {"undone": {"id": action.id, "tool": action.tool, "summary": action.summary}, "effect": result}


def _profile(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    profile = s.get(LearnerProfile, 1) or services.get_profile(s)
    for key, value in spec["before"].items():
        setattr(profile, key, value)
    profile.updated_at = utcnow()
    s.add(profile)
    return "Preferences are back to what they were."


def pause_before(s: Session, goal_id: int) -> dict[str, Any]:
    goal = services.get_goal(s, goal_id)
    return {"kind": "pause", "goal_id": goal_id, "paused_at": goal.paused_at.isoformat() if goal.paused_at else None}


def _pause(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    goal = services.get_goal(s, spec["goal_id"])
    goal.paused_at = datetime.fromisoformat(spec["paused_at"]) if spec["paused_at"] else None
    s.add(goal)
    return f"'{goal.title}' is {'paused' if goal.paused_at else 'running'} again."


def _plan(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    day = date.fromisoformat(spec["day"])
    plan = s.exec(select(DailyPlan).where(DailyPlan.goal_id == spec["goal_id"], DailyPlan.day == day)).first()
    if plan is None:
        return "The plan was already gone."
    for b in s.exec(select(PlanBlock).where(PlanBlock.plan_id == plan.id)).all():
        s.delete(b)
    s.flush()
    previous = spec.get("previous")
    if previous is None:
        s.delete(plan)
        return f"Removed the plan for {spec['day']}."
    plan.hours, plan.window, plan.level, plan.summary = (
        previous["hours"],
        previous["window"],
        previous["level"],
        previous["summary"],
    )
    plan.mode, plan.updated_at = PlanMode(previous["mode"]), utcnow()
    s.add(plan)
    s.flush()
    for b in previous["blocks"]:
        done_at = b.get("completed_at")
        fields = {k: v for k, v in b.items() if k not in ("completed_at", "mode")}
        s.add(
            PlanBlock(
                plan_id=plan.id or 0,
                mode=PlanMode(b["mode"]),
                completed_at=datetime.fromisoformat(done_at) if done_at else None,
                **fields,
            )
        )
    return f"Restored the earlier plan for {spec['day']}."


def _block(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    block = s.get(PlanBlock, spec["block_id"])
    if block is None:
        raise DomainError("That plan block no longer exists.")
    block.status, block.note = BlockStatus(spec["status"]).value, spec["note"]
    block.completed_at = datetime.fromisoformat(spec["completed_at"]) if spec["completed_at"] else None
    s.add(block)
    return f"'{block.title}' is {block.status} again."


def _log(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    log = s.get(LogEntry, spec["log_id"])
    if log is None:
        return "The log was already gone."
    events = s.exec(select(MasteryEvent).where(MasteryEvent.log_id == log.id)).all()
    marks = s.exec(select(ItemCheck).where(ItemCheck.log_id == log.id)).all()
    revised = s.exec(select(RevisionEvent).where(RevisionEvent.log_id == log.id)).all()
    if any(row.voided_at is None for row in [*events, *marks, *revised]):
        raise DomainError("This log has matches recorded against it; undo those first.")
    for row in [*events, *marks, *revised]:  # matches already undone: they go with the log
        s.delete(row)
    s.flush()
    s.delete(log)
    return f"Removed the log for {log.day.isoformat()}."


def _matches(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    log = s.get(LogEntry, spec["log_id"])
    if log is None:
        raise DomainError("That log no longer exists.")
    events = s.exec(
        select(MasteryEvent).where(
            MasteryEvent.log_id == log.id,
            col(MasteryEvent.id) > spec["after_event"],
            col(MasteryEvent.voided_at).is_(None),
        )
    ).all()
    now = utcnow()
    for ev in events:
        ev.voided_at = now
        s.add(ev)
    if "after_check" in spec:  # actions recorded before item marks existed have none to void
        checks.void_for_log(s, log.id or 0, spec["after_check"])
    if "after_revision" in spec:
        revision.void_for_log(s, log.id or 0, spec["after_revision"])
    log.matched_at = datetime.fromisoformat(spec["matched_at"]) if spec["matched_at"] else None
    log.coverage_before, log.coverage_after = spec["coverage_before"], spec["coverage_after"]
    s.add(log)
    s.flush()
    services.refresh_snapshots(s, log.goal_id, since=log.day)
    n = len(events)
    return f"Voided {n} mastery change{'s' if n != 1 else ''} from log {log.id}; coverage is recomputed."


def _checks(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    n = checks.void(s, spec["ids"])
    return f"Reverted {n} concept/outcome mark{'s' if n != 1 else ''}."


def _proposal(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    proposal = s.get(Suggestion, spec["proposal_id"])
    if proposal is None:
        return "The proposal was already gone."
    if proposal.status != SuggestionStatus.PROPOSED:
        raise DomainError(f"The proposal was already {proposal.status.value}.")
    s.delete(proposal)
    return f"Withdrew the proposal '{proposal.title}'."


def _rejection(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    proposal = s.get(Suggestion, spec["proposal_id"])
    if proposal is None or proposal.status != SuggestionStatus.REJECTED:
        raise DomainError("That proposal is no longer rejected.")
    waiting = s.exec(
        select(func.count())
        .select_from(Suggestion)
        .where(Suggestion.goal_id == proposal.goal_id, Suggestion.status == SuggestionStatus.PROPOSED)
    ).one()
    if waiting >= services.MAX_OPEN_PROPOSALS:
        raise DomainError(f"{waiting} proposals already wait; resolve one first.")
    proposal.status, proposal.resolved_at, proposal.decision_note = SuggestionStatus.PROPOSED, None, ""
    s.add(proposal)
    return f"'{proposal.title}' waits for a decision again."


def _resource(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    resource = s.get(Resource, spec["resource_id"])
    if resource is None:
        return "The resource was already gone."
    for topic in s.exec(select(Topic)).all():
        if any(ref.get("resource_id") == resource.id for ref in topic.source_refs):
            raise DomainError(f"Topic '{topic.title}' cites this resource, so it stays.")
    for chunk in s.exec(select(ResourceChunk).where(ResourceChunk.resource_id == resource.id)).all():
        s.delete(chunk)
    s.flush()
    s.delete(resource)
    return f"Removed the resource '{resource.title}'."


def _links(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    for rid, goal_id in spec["previous"].items():
        resource = s.get(Resource, int(rid))
        if resource is not None:
            resource.goal_id = goal_id
            s.add(resource)
    return "Resources are linked as before."


def _has_activity(s: Session, goal_id: int) -> bool:
    return any(
        s.exec(query).first() is not None
        for query in (
            select(DailyPlan.id).where(DailyPlan.goal_id == goal_id),
            select(LogEntry.id).where(LogEntry.goal_id == goal_id),
            select(Suggestion.id).where(Suggestion.goal_id == goal_id),
        )
    )


def _goal(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    goal = s.get(Goal, spec["goal_id"])
    if goal is None:
        return "The goal was already gone."
    if goal.status != "draft" or s.exec(select(Module.id).where(Module.goal_id == goal.id)).first() is not None:
        raise DomainError("The goal has a roadmap now; undo that first.")
    if _has_activity(s, goal.id or 0):
        raise DomainError("The goal has plans, logs or proposals, so it stays.")
    for r in s.exec(select(Resource).where(Resource.goal_id == goal.id)).all():
        r.goal_id = None
        s.add(r)
    for v in s.exec(select(GoalVersion).where(GoalVersion.goal_id == goal.id)).all():
        s.delete(v)
    for snap in s.exec(select(CoverageSnapshot).where(CoverageSnapshot.goal_id == goal.id)).all():
        s.delete(snap)
    s.flush()
    s.delete(goal)
    return f"Removed the draft goal '{goal.title}'."


def _draft(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    """Undo draft_roadmap on a new goal: remove the whole draft, roadmap included."""
    goal = s.get(Goal, spec["goal_id"])
    if goal is None:
        return "The draft was already gone."
    if goal.status != "draft":
        raise DomainError("The goal is active now, so it stays. Delete it with delete_goal if the learner wants.")
    if _has_activity(s, goal.id or 0):
        raise DomainError("The goal has plans, logs or proposals, so it stays.")
    topic_ids = select(Topic.id).join(Module).where(Module.goal_id == goal.id)
    if s.exec(select(NoteSheet.id).where(col(NoteSheet.topic_id).in_(topic_ids))).first() is not None:
        raise DomainError("Notes were written for this draft's topics, so it stays.")
    services.delete_goal(s, goal.id or 0)
    return f"Removed the draft goal '{goal.title}' and its roadmap."


def _multi(s: Session, repo: NotesRepo, spec: dict[str, Any]) -> str:
    """Undo an action that made several changes: reverse each step, newest first."""
    effects = [_HANDLERS[step["kind"]](s, repo, step) for step in reversed(spec["steps"])]
    return " ".join(effects)


def _structure(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    goal = services.get_goal(s, spec["goal_id"])
    if goal.status != "draft":
        raise DomainError("The goal is active now; its roadmap changes only through proposals.")
    topic_ids = select(Topic.id).join(Module).where(Module.goal_id == goal.id)
    if s.exec(select(NoteSheet.id).where(col(NoteSheet.topic_id).in_(topic_ids))).first() is not None:
        raise DomainError("Notes were written for this draft's topics, so its roadmap stays.")
    modules = [services.ModuleIn.model_validate(m) for m in spec["previous"]]
    counts = services.set_goal_structure(s, goal.id or 0, modules)
    return f"The draft roadmap is back to {counts['modules']} modules and {counts['topics']} topics."


def _activation(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    goal = services.get_goal(s, spec["goal_id"])
    if _has_activity(s, goal.id or 0):
        raise DomainError("The goal already has plans, logs or proposals, so it stays active.")
    goal.status = "draft"
    s.add(goal)
    version = s.exec(
        select(GoalVersion).where(GoalVersion.goal_id == goal.id).order_by(col(GoalVersion.id).desc())
    ).first()
    if version is not None and version.reason == "Roadmap approved by the learner":
        s.delete(version)
    return f"'{goal.title}' is a draft again."


def _notes(s: Session, repo: NotesRepo, spec: dict[str, Any]) -> str:
    try:
        repo.revert(spec["commit"], f"undo: {spec['commit'][:10]}")
    except ValueError as exc:
        raise DomainError(f"The notes were edited again after that ({exc}); undo those edits first.") from exc
    notes_svc.sync_sheet(s, repo, spec["topic_id"])
    return "The notes are back to how they were."


def _roadmap(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import editing

    return editing.restore(s, spec)


def _focus(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import focus

    return focus.restore(s, spec)


def _focus_new(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import focus

    return focus.remove_new(s, spec)


def _focus_tick(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import focus

    return focus.undo_tick(s, spec)


def _focus_untick(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import focus

    return focus.undo_untick(s, spec)


def _revision(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    n = revision.void(s, spec["ids"])
    return f"Removed {n} revision{'s' if n != 1 else ''}."


def _quiz(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import quiz

    return quiz.restore(s, spec)


def _quiz_new(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import quiz

    return quiz.remove_new(s, spec)


def _quiz_attempt(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import quiz

    return quiz.void_attempt(s, spec)


def _dates(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import dates

    return dates.restore(s, spec)


def _review(s: Session, _repo: NotesRepo, spec: dict[str, Any]) -> str:
    from . import review

    return review.restore(s, spec)


_HANDLERS = {
    "dates": _dates,
    "quiz": _quiz,
    "quiz_new": _quiz_new,
    "quiz_attempt": _quiz_attempt,
    "review": _review,
    "revision": _revision,
    "roadmap": _roadmap,
    "focus": _focus,
    "focus_new": _focus_new,
    "focus_tick": _focus_tick,
    "focus_untick": _focus_untick,
    "profile": _profile,
    "plan": _plan,
    "block": _block,
    "log": _log,
    "matches": _matches,
    "checks": _checks,
    "proposal": _proposal,
    "rejection": _rejection,
    "resource": _resource,
    "links": _links,
    "goal": _goal,
    "draft": _draft,
    "multi": _multi,
    "structure": _structure,
    "activation": _activation,
    "pause": _pause,
    "notes": _notes,
}
