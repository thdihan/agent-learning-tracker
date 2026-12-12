"""Progress inside a topic: which of its concepts are covered and which outcomes are met.

A topic's level says how far the learner got overall; these marks say what is still open, so a
topic that was only half done no longer reads as finished. Marks are append-only like mastery
(`ItemCheck`): the latest event per item that is not voided is its state, and undo voids events.

An agent marks items only from the learner's own words: with a log's matches
(`MatchIn.concepts` / `MatchIn.outcomes`) or, for logs written before marks existed, with
`mark_items_from_log`, quoting the log. Agents only mark items done. The learner marks and
unmarks anything by hand (`set_item`, `set_by="you"`).

Rule: an agent may raise a topic to applied (3) only when every outcome is met. For the learner
it is a warning (`level_warning`).
"""

from datetime import date
from typing import Any

from sqlmodel import Session, col, func, select

from .models import Goal, ItemCheck, LogEntry, Mastery, Module, Topic, utcnow
from .services import DomainError, clean_text

KINDS = ("concept", "outcome")


def norm(text: str) -> str:
    return " ".join(clean_text(text).split()).casefold()


def _items(topic: Topic, kind: str) -> list[str]:
    return list(topic.concepts if kind == "concept" else topic.outcomes)


def current(s: Session, topic_ids: list[int]) -> dict[int, dict[tuple[str, str], bool]]:
    """Per topic, the state of every item that was ever marked: {(kind, normalized text): done}."""
    out: dict[int, dict[tuple[str, str], bool]] = {tid: {} for tid in topic_ids}
    if not topic_ids:
        return out
    rows = s.exec(
        select(ItemCheck)
        .where(col(ItemCheck.topic_id).in_(topic_ids), col(ItemCheck.voided_at).is_(None))
        .order_by(col(ItemCheck.id))
    ).all()
    for row in rows:
        out[row.topic_id][(row.kind, norm(row.item))] = row.done
    return out


def done_items(topic: Topic, state: dict[tuple[str, str], bool], kind: str) -> list[str]:
    """The topic's items of a kind that are marked done, as the topic words them now."""
    return [clean_text(x) for x in _items(topic, kind) if state.get((kind, norm(x)), False)]


def open_items(topic: Topic, state: dict[tuple[str, str], bool], kind: str) -> list[str]:
    return [clean_text(x) for x in _items(topic, kind) if not state.get((kind, norm(x)), False)]


def summary(topic: Topic, state: dict[tuple[str, str], bool]) -> dict[str, Any]:
    """What goal_tree and the dashboard show for a topic."""
    return {
        "concepts_done": done_items(topic, state, "concept"),
        "outcomes_done": done_items(topic, state, "outcome"),
    }


def resolve(topic: Topic, kind: str, names: list[str]) -> tuple[list[str], list[str]]:
    """Match names to the topic's items. Returns (items as stored, problems)."""
    by_norm = {norm(x): x for x in _items(topic, kind)}
    found: list[str] = []
    problems: list[str] = []
    for name in names:
        item = by_norm.get(norm(name))
        if item is None:
            listed = "; ".join(clean_text(x) for x in _items(topic, kind)) or "none"
            problems.append(f"'{topic.title}' has no {kind} '{clean_text(name)}' (its {kind}s: {listed})")
        elif item not in found:
            found.append(item)
    return found, problems


def outcomes_met_after(topic: Topic, state: dict[tuple[str, str], bool], adding: list[str]) -> bool:
    """Whether every outcome is met once ``adding`` (outcome texts) are marked too."""
    new = {norm(x) for x in adding}
    return all(state.get(("outcome", norm(o)), False) or norm(o) in new for o in topic.outcomes)


def applied_problem(topic: Topic, state: dict[tuple[str, str], bool], adding: list[str]) -> str | None:
    """The agent refusal for raising a topic to applied while outcomes are open."""
    if outcomes_met_after(topic, state, adding):
        return None
    new = {norm(x) for x in adding}
    missing = [
        clean_text(o) for o in topic.outcomes if not state.get(("outcome", norm(o)), False) and norm(o) not in new
    ]
    return (
        f"'{topic.title}' can reach applied only when every outcome is met; still open: {'; '.join(missing)}. "
        "Pass the outcomes the log shows in outcomes, or record a lower level"
    )


def level_warning(s: Session, topic: Topic, level: int) -> str | None:
    """For the learner: setting applied with outcomes open is allowed, with a warning."""
    if level < int(Mastery.APPLIED):
        return None
    state = current(s, [topic.id or 0])[topic.id or 0]
    open_outcomes = open_items(topic, state, "outcome")
    if not open_outcomes:
        return None
    return f"'{topic.title}' is set to applied, but {len(open_outcomes)} outcome(s) are not ticked yet."


def add(
    s: Session,
    topic: Topic,
    kind: str,
    items: list[str],
    *,
    done: bool = True,
    log_id: int | None = None,
    day: date | None = None,
    evidence: str = "",
    set_by: str = "agent",
) -> list[ItemCheck]:
    """Record marks for items whose state changes; items already in that state are skipped."""
    state = current(s, [topic.id or 0])[topic.id or 0]
    rows: list[ItemCheck] = []
    for item in items:
        if state.get((kind, norm(item)), False) == done:
            continue
        row = ItemCheck(
            topic_id=topic.id or 0,
            log_id=log_id,
            kind=kind,
            item=item,
            done=done,
            day=day or date.today(),
            evidence=evidence.strip()[:500],
            set_by=set_by,
        )
        s.add(row)
        rows.append(row)
        state[(kind, norm(item))] = done
    s.flush()
    return rows


def last_id(s: Session) -> int:
    return s.exec(select(func.max(ItemCheck.id))).one() or 0


# --- the agent: marks from a log written earlier --------------------------------------------


def mark_items_from_log(
    s: Session, log_id: int, topic_id: int, concepts: list[str], outcomes: list[str], evidence: str
) -> dict[str, Any]:
    """Mark a topic's concepts and outcomes done from a log already stored (before marks existed,
    or a match that left them out). The evidence must be the log's own words. Only marks done."""
    from . import services

    log = s.get(LogEntry, log_id)
    if log is None:
        raise DomainError(f"No log with id {log_id}.")
    leaves, paths = services._topic_paths(s, log.goal_id)
    topic = next((t for t in leaves if t.id == topic_id), None)
    if topic is None:
        raise DomainError(f"Topic {topic_id} is not an atomic topic of the log's goal.")
    if not concepts and not outcomes:
        raise DomainError("Name at least one concept or outcome the log shows.")
    quote = evidence.strip()
    if not quote:
        raise DomainError("Quote the words from the log that show these items (evidence).")
    if norm(quote) not in norm(log.raw_text):
        raise DomainError(f"The evidence must be words from log {log_id}; '{quote[:80]}' is not in it.")
    found_c, problems = resolve(topic, "concept", concepts)
    found_o, more = resolve(topic, "outcome", outcomes)
    if problems + more:
        raise DomainError("Nothing was marked. " + "; ".join(problems + more) + ".")
    rows = add(s, topic, "concept", found_c, log_id=log_id, day=log.day, evidence=quote)
    rows += add(s, topic, "outcome", found_o, log_id=log_id, day=log.day, evidence=quote)
    state = current(s, [topic_id])[topic_id]
    return {
        "topic_id": topic_id,
        "path": paths[topic_id],
        "marked": [{"kind": r.kind, "item": clean_text(r.item)} for r in rows],
        "ids": [r.id for r in rows],
        "open_concepts": open_items(topic, state, "concept"),
        "open_outcomes": open_items(topic, state, "outcome"),
    }


# --- the learner: by hand -----------------------------------------------------------------


def set_item(s: Session, topic_id: int, kind: str, item: str, done: bool, day: date) -> dict[str, Any]:
    if kind not in KINDS:
        raise DomainError("kind is 'concept' or 'outcome'.")
    topic = s.get(Topic, topic_id)
    module = s.get(Module, topic.module_id) if topic is not None else None
    if topic is None or module is None or topic.removed or module.removed or topic.kind == "section":
        raise DomainError("That topic is not on the roadmap (sections have no concepts of their own).")
    goal = s.get(Goal, module.goal_id)
    if goal is None or goal.status != "active":
        raise DomainError("Progress counts on active roadmaps only. Activate the roadmap first.")
    found, problems = resolve(topic, kind, [item])
    if problems:
        raise DomainError(problems[0] + ".")
    rows = add(s, topic, kind, found, done=done, day=day, set_by="you")
    state = current(s, [topic_id])[topic_id]
    return {
        "topic_id": topic_id,
        "goal_id": module.goal_id,
        "title": clean_text(topic.title),
        "item": clean_text(found[0]),
        "changed": len(rows),
        "ids": [r.id for r in rows],
        **summary(topic, state),
    }


# --- undo -----------------------------------------------------------------------------------


def undo_spec(ids: list[int | None]) -> dict[str, Any]:
    return {"kind": "checks", "ids": [i for i in ids if i is not None]}


def void(s: Session, ids: list[int]) -> int:
    rows = s.exec(select(ItemCheck).where(col(ItemCheck.id).in_(ids), col(ItemCheck.voided_at).is_(None))).all()
    now = utcnow()
    for row in rows:
        row.voided_at = now
        s.add(row)
    s.flush()
    return len(rows)


def void_for_log(s: Session, log_id: int, after_id: int) -> int:
    rows = s.exec(
        select(ItemCheck.id).where(
            ItemCheck.log_id == log_id, col(ItemCheck.id) > after_id, col(ItemCheck.voided_at).is_(None)
        )
    ).all()
    return void(s, [i for i in rows if i is not None])
