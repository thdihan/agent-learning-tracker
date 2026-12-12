"""Focuses: the learner's short-term goals.

A focus is a set of atomic roadmap topics to finish, with no daily deadline. The learner picks any
part of a roadmap (a module, a section or one topic) and the focus holds every atomic topic under
it, in roadmap order. Finishing an item records a mastery event at once, so the roadmap, coverage
and progress move as soon as it is ticked. A topic can come back in a later focus for another
round: each round aims one mastery level higher (introduced, practiced, applied).

An item is done while its mastery event stands. Undo, or undoing the log that finished it, voids
the event and the item is open again; "done" is never stored twice.

Agents follow the learner here: a focus an agent creates waits as "proposed" until the learner
starts it, unless the learner asked for it in the conversation (``learner_asked``).
"""

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlmodel import Session, col, select

from . import services
from .models import Focus, FocusItem, FocusStatus, Mastery, MasteryEvent, Module, NoteSheet, Topic, utcnow
from .services import DomainError, Text

# --- inputs ---------------------------------------------------------------------------------


class Pick(BaseModel):
    kind: Literal["module", "section", "topic"] = Field(
        description="What was picked: a whole module, a section (or subsection), or one topic."
    )
    id: int = Field(description="Its id, from the roadmap (get_goal / goal_tree).")


class FocusNew(BaseModel):
    goal_id: int
    picks: list[Pick] = Field(min_length=1, description="The parts of the roadmap to focus on.")
    title: Text = Field(default="", description="A short name, e.g. 'OOP this week'. Default: from the picks.")
    note: Text = Field(default="", description="Optional: why, or how the learner wants to go about it.")
    target_date: date | None = Field(default=None, description="Optional day to finish by.")


class FocusEdit(BaseModel):
    """Only the fields sent change; send target_date as null to clear it."""

    title: Text | None = Field(default=None, min_length=1)
    note: Text | None = None
    target_date: date | None = None
    status: Literal["active", "closed"] | None = Field(
        default=None, description="'active' starts a proposed focus or reopens a closed one; 'closed' puts it away."
    )


OPEN = (FocusStatus.ACTIVE.value, FocusStatus.PROPOSED.value)


# --- reading ----------------------------------------------------------------------------------


def get_focus(s: Session, focus_id: int) -> Focus:
    focus = s.get(Focus, focus_id)
    if focus is None:
        raise DomainError(f"No focus with id {focus_id}.")
    return focus


def _get_item(s: Session, item_id: int) -> tuple[FocusItem, Focus]:
    item = s.get(FocusItem, item_id)
    if item is None:
        raise DomainError(f"No focus item with id {item_id}.")
    return item, get_focus(s, item.focus_id)


def _items(s: Session, focus_id: int) -> list[FocusItem]:
    return list(s.exec(select(FocusItem).where(FocusItem.focus_id == focus_id).order_by(col(FocusItem.position))).all())


def _standing(s: Session, items: list[FocusItem]) -> dict[int, MasteryEvent]:
    """The items that are done: item id -> the mastery event that finished it (not voided)."""
    ids = [i.event_id for i in items if i.event_id is not None]
    if not ids:
        return {}
    events = {
        e.id: e
        for e in s.exec(
            select(MasteryEvent).where(col(MasteryEvent.id).in_(ids), col(MasteryEvent.voided_at).is_(None))
        ).all()
    }
    return {i.id or 0: events[i.event_id] for i in items if i.event_id in events}


def _ordered_topics(s: Session, goal_id: int) -> tuple[list[Topic], dict[int, Module]]:
    """A goal's live nodes in roadmap order (depth first), and its live modules by id."""
    modules = {
        m.id or 0: m
        for m in s.exec(
            select(Module)
            .where(Module.goal_id == goal_id, col(Module.removed).is_(False))
            .order_by(col(Module.position))
        ).all()
    }
    live = services._live(services._goal_topics(s, goal_id))
    out: list[Topic] = []

    def walk(module_id: int, parent_id: int | None) -> None:
        for t in sorted((t for t in live if t.module_id == module_id and t.parent_id == parent_id), key=_pos):
            out.append(t)
            walk(module_id, t.id)

    for mid in modules:
        walk(mid, None)
    return out, modules


def _pos(t: Topic) -> int:
    return t.position


def _trail(t: Topic, by_id: dict[int | None, Topic], modules: dict[int, Module]) -> list[str]:
    """Module and section titles above a topic."""
    parts: list[str] = []
    node = t
    while node.parent_id is not None and node.parent_id in by_id:
        node = by_id[node.parent_id]
        parts.append(node.title)
    module = modules.get(t.module_id)
    if module is not None:
        parts.append(module.title)
    return list(reversed(parts))


def state(s: Session, focus: Focus, items: list[FocusItem] | None = None) -> str:
    """proposed, active, done (active with every item done) or closed."""
    if focus.status != FocusStatus.ACTIVE.value:
        return focus.status
    items = _items(s, focus.id or 0) if items is None else items
    return "done" if items and len(_standing(s, items)) == len(items) else "active"


def focus_dict(s: Session, focus: Focus) -> dict[str, Any]:
    goal = services.get_goal(s, focus.goal_id)
    items = _items(s, focus.id or 0)
    done = _standing(s, items)
    topics, modules = _ordered_topics(s, focus.goal_id)
    by_id: dict[int | None, Topic] = {t.id: t for t in topics}
    all_topics = {t.id: t for t in s.exec(select(Topic).where(col(Topic.id).in_([i.topic_id for i in items]))).all()}
    mastery = services.current_mastery(s, [i.topic_id for i in items])
    notes = set(
        s.exec(select(NoteSheet.topic_id).where(col(NoteSheet.topic_id).in_([i.topic_id for i in items]))).all()
    )
    out_items = []
    for i in items:
        t = all_topics.get(i.topic_id)
        if t is None:
            continue
        trail = _trail(t, by_id, modules)
        ev = done.get(i.id or 0)
        module_ids = list(modules)
        out_items.append(
            {
                "id": i.id,
                "topic_id": i.topic_id,
                "title": t.title,
                "module": trail[0] if trail else "",
                "module_index": module_ids.index(t.module_id) if t.module_id in module_ids else 0,
                "sections": trail[1:],
                "est_hours": t.est_hours,
                "mastery": int(mastery.get(i.topic_id, Mastery.NOT_STARTED)),
                "target_level": i.target_level,
                "round": i.round,
                "done": ev is not None,
                "done_at": i.done_at.isoformat() if ev is not None and i.done_at else None,
                "done_level": int(ev.level) if ev is not None else None,
                "removed": t.id not in by_id,
                "has_note": t.id in notes,
            }
        )
    live_items = [x for x in out_items if not x["removed"]]
    hours_total = sum(x["est_hours"] for x in live_items)
    hours_done = sum(x["est_hours"] for x in live_items if x["done"])
    today = services.today(s)
    nxt = next((x for x in live_items if not x["done"]), None)
    return {
        "id": focus.id,
        "goal_id": focus.goal_id,
        "goal_title": goal.title,
        "goal_paused": goal.paused_at is not None,
        "title": focus.title,
        "note": focus.note,
        "target_date": focus.target_date.isoformat() if focus.target_date else None,
        "days_left": (focus.target_date - today).days if focus.target_date else None,
        "status": state(s, focus, items),
        "created_by": focus.created_by,
        "created_at": focus.created_at.isoformat(),
        "closed_at": focus.closed_at.isoformat() if focus.closed_at else None,
        "picks": focus.picks,
        "done": sum(1 for x in live_items if x["done"]),
        "total": len(live_items),
        "hours_done": round(hours_done, 2),
        "hours_total": round(hours_total, 2),
        "next": nxt,
        "items": out_items,
    }


def list_focuses(s: Session, goal_id: int | None = None, include_closed: bool = False) -> list[dict[str, Any]]:
    """Open focuses first (proposed, then active, newest first), then closed ones when asked."""
    query = select(Focus)
    if goal_id is not None:
        query = query.where(Focus.goal_id == goal_id)
    if not include_closed:
        query = query.where(col(Focus.status).in_(OPEN))
    focuses = list(s.exec(query.order_by(col(Focus.id).desc())).all())
    rank = {FocusStatus.PROPOSED.value: 0, FocusStatus.ACTIVE.value: 1, FocusStatus.CLOSED.value: 2}
    focuses.sort(key=lambda f: rank.get(f.status, 3))
    return [focus_dict(s, f) for f in focuses]


def open_items_by_topic(s: Session, topic_ids: list[int]) -> dict[int, dict[str, Any]]:
    """For the roadmap: topic id -> the open focus it is waiting in ({"id", "title", "status"})."""
    if not topic_ids:
        return {}
    rows = s.exec(
        select(FocusItem, Focus).join(Focus).where(col(FocusItem.topic_id).in_(topic_ids), col(Focus.status).in_(OPEN))
    ).all()
    items = [r[0] for r in rows]
    done = _standing(s, items)
    out: dict[int, dict[str, Any]] = {}
    for item, focus in rows:
        if (item.id or 0) not in done:
            out[item.topic_id] = {"id": focus.id, "title": focus.title, "status": focus.status}
    return out


def rounds(s: Session, topic_ids: list[int]) -> dict[int, int]:
    """How many times each topic has been finished in a focus."""
    items = list(s.exec(select(FocusItem).where(col(FocusItem.topic_id).in_(topic_ids))).all()) if topic_ids else []
    done = _standing(s, items)
    out: dict[int, int] = {}
    for i in items:
        if (i.id or 0) in done:
            out[i.topic_id] = out.get(i.topic_id, 0) + 1
    return out


# --- writing ----------------------------------------------------------------------------------


def _expand(s: Session, goal_id: int, picks: list[Pick]) -> tuple[list[Topic], list[dict[str, Any]]]:
    """The atomic topics under the picks, in roadmap order, and the picks as stored."""
    topics, modules = _ordered_topics(s, goal_id)
    by_id = {t.id: t for t in topics}
    wanted: set[int] = set()
    stored: list[dict[str, Any]] = []
    for p in picks:
        if p.kind == "module":
            module = modules.get(p.id)
            if module is None:
                raise DomainError(f"Module {p.id} is not a current module of this roadmap.")
            wanted |= {t.id or 0 for t in topics if t.module_id == p.id and t.kind != "section"}
            stored.append({"kind": "module", "id": p.id, "title": module.title})
            continue
        node = by_id.get(p.id)
        if node is None:
            raise DomainError(f"{p.kind.capitalize()} {p.id} is not a current part of this roadmap.")
        wanted |= {t.id or 0 for t in services._descendant_leaves(node, topics)}
        stored.append({"kind": "section" if node.kind == "section" else "topic", "id": p.id, "title": node.title})
    return [t for t in topics if t.id in wanted], stored


def _open_elsewhere(s: Session, topic_ids: list[int], except_focus: int | None) -> set[int]:
    """Topics already waiting in another open focus."""
    return {
        tid for tid, f in open_items_by_topic(s, topic_ids).items() if except_focus is None or f["id"] != except_focus
    }


def _target(level: Mastery) -> int:
    """The level a new round aims for: the next one up (applied stays applied: a review round)."""
    return min(int(level) + 1, int(Mastery.APPLIED))


def _add_items(s: Session, focus: Focus, topics: list[Topic]) -> tuple[int, list[str]]:
    """Add topics to a focus; returns how many were added and the titles skipped (and why)."""
    existing = _items(s, focus.id or 0)
    have = {i.topic_id for i in existing}
    busy = _open_elsewhere(s, [t.id or 0 for t in topics], focus.id)
    mastery = services.current_mastery(s, [t.id or 0 for t in topics])
    finished_before = rounds(s, [t.id or 0 for t in topics])
    position = max((i.position for i in existing), default=-1) + 1
    added, skipped = 0, []
    for t in topics:
        tid = t.id or 0
        if tid in have:
            continue
        if tid in busy:
            skipped.append(f"'{t.title}' is already in another open focus")
            continue
        s.add(
            FocusItem(
                focus_id=focus.id or 0,
                topic_id=tid,
                position=position,
                round=finished_before.get(tid, 0) + 1,
                target_level=_target(mastery[tid]),
            )
        )
        position += 1
        added += 1
    s.flush()
    return added, skipped


def create_focus(s: Session, new: FocusNew, actor: str = "you", learner_asked: bool = False) -> dict[str, Any]:
    goal = services.get_goal(s, new.goal_id)
    if goal.status != "active":
        raise DomainError(f"'{goal.title}' is a draft: approve the roadmap before focusing on part of it.")
    services.check_not_paused(goal)
    topics, picks = _expand(s, new.goal_id, new.picks)
    if not topics:
        raise DomainError("Those picks hold no topics yet.")
    title = new.title.strip() or (picks[0]["title"] if len(picks) == 1 else f"{picks[0]['title']} and more")
    proposed = actor != "you" and not learner_asked
    focus = Focus(
        goal_id=new.goal_id,
        title=title,
        note=new.note.strip(),
        target_date=new.target_date,
        status=FocusStatus.PROPOSED.value if proposed else FocusStatus.ACTIVE.value,
        created_by="you" if actor == "you" else "agent",
        picks=picks,
    )
    s.add(focus)
    s.flush()
    added, skipped = _add_items(s, focus, topics)
    if not added:
        raise DomainError("Nothing to add: " + "; ".join(skipped) + ".")
    return {"focus": focus_dict(s, focus), "skipped": skipped}


def add_picks(s: Session, focus_id: int, picks: list[Pick]) -> dict[str, Any]:
    focus = get_focus(s, focus_id)
    if focus.status == FocusStatus.CLOSED.value:
        raise DomainError(f"'{focus.title}' is closed: reopen it first.")
    topics, stored = _expand(s, focus.goal_id, picks)
    added, skipped = _add_items(s, focus, topics)
    if not added:
        raise DomainError("Nothing new to add" + (": " + "; ".join(skipped) if skipped else "") + ".")
    known = {(p["kind"], p["id"]) for p in focus.picks}
    focus.picks = [*focus.picks, *(p for p in stored if (p["kind"], p["id"]) not in known)]
    s.add(focus)
    s.flush()
    return {"focus": focus_dict(s, focus), "added": added, "skipped": skipped}


def remove_item(s: Session, item_id: int) -> Focus:
    item, focus = _get_item(s, item_id)
    if len(_items(s, focus.id or 0)) == 1:
        raise DomainError("A focus needs at least one topic: close the focus instead.")
    s.delete(item)
    s.flush()
    return focus


def update_focus(s: Session, focus_id: int, edit: FocusEdit) -> Focus:
    focus = get_focus(s, focus_id)
    sent = edit.model_fields_set
    if edit.title is not None:
        focus.title = edit.title.strip()
    if edit.note is not None:
        focus.note = edit.note.strip()
    if "target_date" in sent:
        focus.target_date = edit.target_date
    if edit.status is not None and edit.status != focus.status:
        if edit.status == "active":
            services.check_not_paused(services.get_goal(s, focus.goal_id))
            focus.closed_at = None
        else:
            focus.closed_at = utcnow()
        focus.status = edit.status
    s.add(focus)
    s.flush()
    return focus


def complete_item(
    s: Session, item_id: int, level: int | None = None, note: str = "", actor: str = "you"
) -> tuple[FocusItem, MasteryEvent]:
    """Tick a topic off: record its mastery now, so the roadmap and coverage move at once.

    The learner may record any level (``set_by="you"``). An agent records the item's target level or
    higher, never lower than the topic already has, and says what showed it (``note``)."""
    item, focus = _get_item(s, item_id)
    if focus.status == FocusStatus.PROPOSED.value:
        raise DomainError(f"'{focus.title}' is only proposed: the learner starts it first.")
    if focus.status == FocusStatus.CLOSED.value:
        raise DomainError(f"'{focus.title}' is closed: reopen it to tick topics off.")
    if (item.id or 0) in _standing(s, [item]):
        raise DomainError("That topic is already done in this focus.")
    topic = s.get(Topic, item.topic_id)
    if topic is None or topic.id not in {t.id for t in services._leaf_topics(services._goal_topics(s, focus.goal_id))}:
        raise DomainError("That topic is no longer on the roadmap.")
    level = item.target_level if level is None else level
    if not 1 <= level <= int(Mastery.APPLIED):
        raise DomainError("Level is 1 (introduced), 2 (practiced) or 3 (applied).")
    current = services.current_mastery(s, [topic.id or 0])[topic.id or 0]
    if actor != "you":
        if level < current:
            raise DomainError(f"'{topic.title}' is already at level {int(current)}; only the learner can lower it.")
        if not note.strip():
            raise DomainError("Say what showed the topic is done (note), e.g. what the learner built or explained.")
        if level >= int(Mastery.APPLIED) and level > current:
            from . import checks

            problem = checks.applied_problem(topic, checks.current(s, [topic.id or 0])[topic.id or 0], [])
            if problem:
                raise DomainError(problem.replace("Pass the outcomes the log shows in outcomes", "Mark them first"))
    day = services.today(s)
    event = MasteryEvent(
        topic_id=topic.id or 0,
        day=day,
        level=Mastery(level),
        previous_level=current,
        evidence=note.strip() or f"Done in focus '{focus.title}'",
        evidence_kind="focus",
        learner_confirmed=actor == "you",
        set_by="you" if actor == "you" else "agent",
    )
    s.add(event)
    s.flush()
    item.event_id = event.id
    item.done_at = utcnow()
    item.note = note.strip()
    s.add(item)
    s.flush()
    services.refresh_snapshots(s, focus.goal_id, since=day)
    return item, event


def reopen_item(s: Session, item_id: int) -> tuple[FocusItem, MasteryEvent]:
    """Untick a topic: the mastery it recorded is voided, so the roadmap goes back as it was."""
    item, focus = _get_item(s, item_id)
    event = _standing(s, [item]).get(item.id or 0)
    if event is None:
        raise DomainError("That topic is not done in this focus.")
    event.voided_at = utcnow()
    s.add(event)
    s.flush()
    services.refresh_snapshots(s, focus.goal_id, since=event.day)
    return item, event


def link_events(s: Session, events: list[MasteryEvent]) -> int:
    """A log (or the learner's own levels) reached a focus item's target: that item is done too.
    Undoing the log voids the event, and the item opens again by itself."""
    linked = 0
    for ev in events:
        rows = s.exec(
            select(FocusItem, Focus)
            .join(Focus)
            .where(FocusItem.topic_id == ev.topic_id, Focus.status == FocusStatus.ACTIVE.value)
        ).all()
        for item, _focus in rows:
            if (item.id or 0) in _standing(s, [item]) or int(ev.level) < item.target_level:
                continue
            item.event_id, item.done_at = ev.id, utcnow()
            s.add(item)
            linked += 1
    s.flush()
    return linked


def delete_for_goal(s: Session, goal_id: int) -> int:
    focuses = list(s.exec(select(Focus).where(Focus.goal_id == goal_id)).all())
    for f in focuses:
        for i in _items(s, f.id or 0):
            s.delete(i)
        s.flush()
        s.delete(f)
    s.flush()
    return len(focuses)


# --- undo -------------------------------------------------------------------------------------

_FOCUS_FIELDS = ("title", "note", "status", "picks")


def snapshot(s: Session, focus_id: int) -> dict[str, Any]:
    """A focus and its items as they are now; ``restore`` puts them back."""
    focus = get_focus(s, focus_id)
    return {
        "kind": "focus",
        "focus_id": focus_id,
        "fields": {f: getattr(focus, f) for f in _FOCUS_FIELDS},
        "target_date": focus.target_date.isoformat() if focus.target_date else None,
        "closed_at": focus.closed_at.isoformat() if focus.closed_at else None,
        "items": [
            {
                "id": i.id,
                "topic_id": i.topic_id,
                "position": i.position,
                "round": i.round,
                "target_level": i.target_level,
                "event_id": i.event_id,
                "done_at": i.done_at.isoformat() if i.done_at else None,
                "note": i.note,
            }
            for i in _items(s, focus_id)
        ],
    }


def restore(s: Session, spec: dict[str, Any]) -> str:
    focus = get_focus(s, spec["focus_id"])
    for f, v in spec["fields"].items():
        setattr(focus, f, v)
    focus.target_date = date.fromisoformat(spec["target_date"]) if spec["target_date"] else None
    focus.closed_at = datetime.fromisoformat(spec["closed_at"]) if spec["closed_at"] else None
    s.add(focus)
    known = {x["id"]: x for x in spec["items"]}
    for i in _items(s, focus.id or 0):
        if i.id not in known:
            s.delete(i)
    s.flush()
    for x in spec["items"]:
        item = s.get(FocusItem, x["id"]) or FocusItem(id=x["id"], focus_id=focus.id or 0, topic_id=x["topic_id"])
        item.position, item.round, item.target_level = x["position"], x["round"], x["target_level"]
        item.event_id, item.note = x["event_id"], x["note"]
        item.done_at = datetime.fromisoformat(x["done_at"]) if x["done_at"] else None
        s.add(item)
    s.flush()
    return f"Focus '{focus.title}' is back as it was."


def remove_new(s: Session, spec: dict[str, Any]) -> str:
    """Undo creating a focus."""
    focus = s.get(Focus, spec["focus_id"])
    if focus is None:
        return "That focus is already gone."
    for i in _items(s, focus.id or 0):
        s.delete(i)
    s.flush()
    s.delete(focus)
    s.flush()
    return f"Focus '{focus.title}' is removed."


def tick_undo(item: FocusItem, event: MasteryEvent, before_event: int | None, before_done: Any) -> dict[str, Any]:
    return {
        "kind": "focus_tick",
        "item_id": item.id,
        "event_id": event.id,
        "before_event_id": before_event,
        "before_done_at": before_done.isoformat() if before_done else None,
    }


def undo_tick(s: Session, spec: dict[str, Any]) -> str:
    """Undo ticking a topic off: void the mastery it recorded."""
    event = s.get(MasteryEvent, spec["event_id"])
    item = s.get(FocusItem, spec["item_id"])
    if event is not None and event.voided_at is None:
        event.voided_at = utcnow()
        s.add(event)
    if item is not None:
        item.event_id = spec["before_event_id"]
        item.done_at = datetime.fromisoformat(spec["before_done_at"]) if spec["before_done_at"] else None
        s.add(item)
    s.flush()
    if event is not None:
        services.refresh_snapshots(s, _goal_of_topic(s, event.topic_id), since=event.day)
    return "The topic is open again and its mastery is back where it was."


def undo_untick(s: Session, spec: dict[str, Any]) -> str:
    """Undo unticking: the mastery event stands again."""
    event = s.get(MasteryEvent, spec["event_id"])
    if event is not None:
        event.voided_at = None
        s.add(event)
        s.flush()
        services.refresh_snapshots(s, _goal_of_topic(s, event.topic_id), since=event.day)
    return "The topic is done again."


def _goal_of_topic(s: Session, topic_id: int) -> int:
    topic = s.get(Topic, topic_id)
    module = s.get(Module, topic.module_id) if topic else None
    return module.goal_id if module else 0
