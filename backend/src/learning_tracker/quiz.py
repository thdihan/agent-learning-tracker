"""Quizzes: short self-tests on one atomic topic, written from its notes.

Every question checks one of the topic's concepts or outcomes, so a result says which parts of
the topic hold. A quiz is written by an agent (`create_quiz`), by the learner on the dashboard,
or by a model API ("Generate with AI", `generate`). Agent and AI quizzes meet stricter rules
(at least 3 questions, each tied to a concept or outcome); for the learner those are warnings.

Taking a quiz (`attempt`) stores a `QuizAttempt` and, from its score:

- counts as a revision of a started topic (80%+ good, 50-79% hard, below 50% forgot);
- at 50% or more, marks the concepts and outcomes of the questions answered right;
- when the learner asks (`count_as_practice`), raises an Introduced topic to Practiced if the
  score is 80% or more. Never higher: applied needs real work, not a quiz.

Choice questions are scored by the server; short answers are graded by the learner after they
see the model answer (partly counts half). An agent records an attempt only after the learner
agreed to it. Undo voids the attempt with everything it made.
"""

from collections.abc import Callable
from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session, col, select

from . import checks, llm, revision, services
from .db import session_scope
from .models import EvidenceKind, Goal, ItemCheck, Mastery, Module, Quiz, QuizAttempt, Recall, Topic, utcnow
from .services import DomainError, Text

MAX_QUESTIONS = 10
MIN_AGENT_QUESTIONS = 3
PASS_PCT = 80  # good recall, and the bar to count as practice
HALF_PCT = 50  # hard recall, and the bar to mark items
GRADE_POINTS = {"right": 1.0, "partly": 0.5, "wrong": 0.0}
NOTES_CHARS = 12000
MAX_ATTEMPTS = 3

Grade = Literal["right", "partly", "wrong"]


class QuestionIn(BaseModel):
    kind: Literal["choice", "short"] = Field(description="choice: pick one of 2-5; short: a sentence or two.")
    prompt: Text = Field(min_length=1, max_length=1000, description="The question, answerable from the notes.")
    choices: list[Text] = Field(default_factory=list, max_length=5, description="For choice: 2-5 options.")
    answer: Text = Field(
        min_length=1,
        max_length=1000,
        description="For choice, one of the choices word for word; else the model answer.",
    )
    explanation: Text = Field(default="", max_length=1000, description="Why that is the answer, shown afterwards.")
    concept: Text = Field(default="", description="The topic's concept this checks, copied from the topic.")
    outcome: Text = Field(default="", description="Or the topic's outcome this checks, copied from the topic.")


class QuizIn(BaseModel):
    title: Text = Field(default="", max_length=200)
    questions: list[QuestionIn] = Field(min_length=1, max_length=MAX_QUESTIONS)


class AnswerIn(BaseModel):
    question_id: str
    answer: Text = Field(default="", max_length=2000)
    grade: Grade | None = Field(
        default=None, description="Short answers only: how the learner graded themselves against the model answer."
    )


class AttemptIn(BaseModel):
    answers: list[AnswerIn] = Field(default_factory=list)
    count_as_practice: bool = Field(
        default=False, description="The learner asked to count a pass (80%+) as practice: Introduced → Practiced."
    )


# --- places -----------------------------------------------------------------------------


def _place(s: Session, topic_id: int) -> tuple[Topic, Goal]:
    """The topic, which must be a live atomic topic of an active goal."""
    topic = s.get(Topic, topic_id)
    if topic is None:
        raise DomainError(f"No topic {topic_id}.")
    module = s.get(Module, topic.module_id)
    goal = services.get_goal(s, module.goal_id if module else 0)
    leaves, _ = services._topic_paths(s, goal.id or 0)
    if topic_id not in {t.id for t in leaves}:
        raise DomainError(f"'{topic.title}' is not an atomic topic of a roadmap (it was removed, or it is a section).")
    if goal.status != "active":
        raise DomainError("Quizzes are for active goals. Approve and activate the roadmap first.")
    return topic, goal


def get_quiz(s: Session, quiz_id: int) -> Quiz:
    quiz = s.get(Quiz, quiz_id)
    if quiz is None or quiz.removed_at is not None:
        raise DomainError(f"No quiz {quiz_id}.")
    return quiz


# --- writing ----------------------------------------------------------------------------


def check(topic: Topic, body: QuizIn, strict: bool) -> tuple[list[dict[str, Any]], list[str]]:
    """The questions as stored, and warnings. Raises DomainError listing every problem.

    Hard rules for everyone: a choice question has 2-5 different choices with the answer among
    them; a concept or outcome is one of the topic's. `strict` (agents and AI) also refuses
    fewer than 3 questions and questions tied to nothing; for the learner those are warnings."""
    problems: list[str] = []
    soft: list[str] = []
    stored: list[dict[str, Any]] = []
    for n, q in enumerate(body.questions, start=1):
        where = f"Question {n}"
        choices = [c for c in (x.strip() for x in q.choices) if c]
        if q.kind == "choice":
            if len(choices) < 2:
                problems.append(f"{where} is a choice question with fewer than 2 choices")
            if len({checks.norm(c) for c in choices}) != len(choices):
                problems.append(f"{where} has the same choice twice")
            match = [c for c in choices if checks.norm(c) == checks.norm(q.answer)]
            if choices and not match:
                problems.append(f"{where}: the answer '{q.answer}' is not one of its choices")
            answer = match[0] if match else q.answer
        else:
            choices, answer = [], q.answer
        concept = outcome = ""
        if q.concept.strip():
            found, bad = checks.resolve(topic, "concept", [q.concept])
            problems += [f"{where}: {p}" for p in bad]
            concept = found[0] if found else ""
        if q.outcome.strip():
            found, bad = checks.resolve(topic, "outcome", [q.outcome])
            problems += [f"{where}: {p}" for p in bad]
            outcome = found[0] if found else ""
        if not q.concept.strip() and not q.outcome.strip():
            soft.append(f"{where} checks none of the topic's concepts or outcomes")
        stored.append(
            {
                "id": f"q{n}",
                "kind": q.kind,
                "prompt": q.prompt,
                "choices": choices,
                "answer": answer,
                "explanation": q.explanation,
                "concept": concept,
                "outcome": outcome,
            }
        )
    if len(body.questions) < MIN_AGENT_QUESTIONS:
        soft.append(
            f"The quiz has {len(body.questions)} question(s); {MIN_AGENT_QUESTIONS} or more test a topic better"
        )
    if strict:
        problems += soft
        soft = []
    if problems:
        raise DomainError("The quiz was refused: " + "; ".join(problems) + ".")
    return stored, soft


def _title(topic: Topic, body: QuizIn) -> str:
    return body.title.strip() or f"Quiz: {topic.title}"


def create(s: Session, topic_id: int, body: QuizIn, actor: str) -> tuple[Quiz, list[str]]:
    topic, _goal = _place(s, topic_id)
    questions, warnings = check(topic, body, strict=actor != "you")
    quiz = Quiz(topic_id=topic_id, title=_title(topic, body), questions=questions, created_by=actor)
    s.add(quiz)
    s.flush()
    return quiz, warnings


def snapshot(quiz: Quiz) -> dict[str, Any]:
    """The undo record for an edit or removal: the quiz as it was."""
    return {
        "kind": "quiz",
        "id": quiz.id,
        "title": quiz.title,
        "questions": quiz.questions,
        "removed_at": quiz.removed_at.isoformat() if quiz.removed_at else None,
    }


def update(s: Session, quiz_id: int, body: QuizIn, actor: str) -> tuple[Quiz, list[str], dict[str, Any]]:
    quiz = get_quiz(s, quiz_id)
    topic, _goal = _place(s, quiz.topic_id)
    questions, warnings = check(topic, body, strict=actor != "you")
    before = snapshot(quiz)
    quiz.title, quiz.questions, quiz.updated_at = _title(topic, body), questions, utcnow()
    s.add(quiz)
    s.flush()
    return quiz, warnings, before


def remove(s: Session, quiz_id: int) -> tuple[Quiz, dict[str, Any]]:
    """Remove softly: past attempts keep their quiz."""
    quiz = get_quiz(s, quiz_id)
    before = snapshot(quiz)
    quiz.removed_at = utcnow()
    s.add(quiz)
    s.flush()
    return quiz, before


# --- reading ----------------------------------------------------------------------------


def _attempts(s: Session, quiz_ids: list[int]) -> dict[int, list[QuizAttempt]]:
    out: dict[int, list[QuizAttempt]] = {qid: [] for qid in quiz_ids}
    if not quiz_ids:
        return out
    for a in s.exec(
        select(QuizAttempt)
        .where(col(QuizAttempt.quiz_id).in_(quiz_ids), col(QuizAttempt.voided_at).is_(None))
        .order_by(col(QuizAttempt.day), col(QuizAttempt.id))
    ).all():
        out[a.quiz_id].append(a)
    return out


def attempt_dict(a: QuizAttempt) -> dict[str, Any]:
    return {
        "id": a.id,
        "quiz_id": a.quiz_id,
        "day": a.day.isoformat(),
        "score_pct": round(a.score_pct),
        "results": a.results,
        "set_by": a.set_by,
        "log_id": a.log_id,
        "revision_id": a.revision_id,
    }


def quiz_dict(s: Session, quiz: Quiz, with_key: bool = True) -> dict[str, Any]:
    """A quiz with its past scores. Without the key, answers and explanations are left out
    (for taking it); choices stay."""
    hidden = {"answer", "explanation"}
    attempts = _attempts(s, [quiz.id or 0])[quiz.id or 0]
    topic = s.get(Topic, quiz.topic_id)
    return {
        "id": quiz.id,
        "topic_id": quiz.topic_id,
        "topic": topic.title if topic else "",
        "title": quiz.title,
        "created_by": quiz.created_by,
        "updated_at": quiz.updated_at.isoformat(),
        "questions": [q if with_key else {k: v for k, v in q.items() if k not in hidden} for q in quiz.questions],
        "attempts": [attempt_dict(a) for a in reversed(attempts)],
        "best_pct": max((round(a.score_pct) for a in attempts), default=None),
        "last_pct": round(attempts[-1].score_pct) if attempts else None,
    }


def _summary(quiz: Quiz, attempts: list[QuizAttempt], path: str = "") -> dict[str, Any]:
    return {
        "id": quiz.id,
        "topic_id": quiz.topic_id,
        "path": path,
        "title": quiz.title,
        "questions": len(quiz.questions),
        "created_by": quiz.created_by,
        "attempts": len(attempts),
        "last_pct": round(attempts[-1].score_pct) if attempts else None,
        "last_day": attempts[-1].day.isoformat() if attempts else None,
        "best_pct": max((round(a.score_pct) for a in attempts), default=None),
    }


def list_quizzes(s: Session, goal_id: int | None = None, topic_id: int | None = None) -> list[dict[str, Any]]:
    """Live quizzes of a topic, of a goal, or of every goal, with their scores."""
    query = select(Quiz).where(col(Quiz.removed_at).is_(None))
    paths: dict[int, str] = {}
    if topic_id is not None:
        query = query.where(Quiz.topic_id == topic_id)
    if goal_id is not None:
        leaves, paths = services._topic_paths(s, goal_id)
        query = query.where(col(Quiz.topic_id).in_([t.id for t in leaves]))
    quizzes = list(s.exec(query.order_by(col(Quiz.id))).all())
    attempts = _attempts(s, [q.id or 0 for q in quizzes])
    return [_summary(q, attempts[q.id or 0], paths.get(q.topic_id, "")) for q in quizzes]


def topics_with_quiz(s: Session, topic_ids: list[int]) -> set[int]:
    if not topic_ids:
        return set()
    rows = s.exec(select(Quiz.topic_id).where(col(Quiz.topic_id).in_(topic_ids), col(Quiz.removed_at).is_(None))).all()
    return set(rows)


def week_figures(s: Session, topic_ids: list[int], start: date, end: date) -> dict[str, Any]:
    """Quizzes taken between two days and their average score, for the weekly review."""
    if not topic_ids:
        return {"taken": 0, "avg_pct": None}
    rows = s.exec(
        select(QuizAttempt.score_pct)
        .join(Quiz, col(Quiz.id) == col(QuizAttempt.quiz_id))
        .where(
            col(Quiz.topic_id).in_(topic_ids),
            col(QuizAttempt.voided_at).is_(None),
            QuizAttempt.day >= start,
            QuizAttempt.day <= end,
        )
    ).all()
    return {"taken": len(rows), "avg_pct": round(sum(rows) / len(rows)) if rows else None}


# --- taking -----------------------------------------------------------------------------


def score(quiz: Quiz, body: AttemptIn) -> tuple[list[dict[str, Any]], float]:
    """Grade every question. Choice questions are graded here; short ones need the learner's grade.
    A question left out counts as wrong."""
    given = {a.question_id: a for a in body.answers}
    unknown = [qid for qid in given if qid not in {q["id"] for q in quiz.questions}]
    if unknown:
        raise DomainError(f"The quiz has no question {', '.join(unknown)}.")
    results: list[dict[str, Any]] = []
    points = 0.0
    for q in quiz.questions:
        a = given.get(q["id"])
        answer = a.answer.strip() if a else ""
        if q["kind"] == "choice":
            grade: str = "right" if answer and checks.norm(answer) == checks.norm(q["answer"]) else "wrong"
        elif a is None or not answer:
            grade = "wrong"
        elif a.grade is None:
            raise DomainError(f"Grade the short answer to {q['id']} against the model answer: right, partly or wrong.")
        else:
            grade = a.grade
        points += GRADE_POINTS[grade]
        results.append({"question_id": q["id"], "answer": answer, "grade": grade})
    return results, 100 * points / max(1, len(quiz.questions))


def recall_for(pct: float) -> Recall:
    if pct >= PASS_PCT:
        return Recall.GOOD
    return Recall.HARD if pct >= HALF_PCT else Recall.FORGOT


def attempt(s: Session, quiz_id: int, body: AttemptIn, actor: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Record a go at a quiz with its effects (see the module docstring).
    Returns the result and its undo record (kind multi)."""
    quiz = get_quiz(s, quiz_id)
    topic, goal = _place(s, quiz.topic_id)
    results, pct = score(quiz, body)
    tid = topic.id or 0
    level = services.current_mastery(s, [tid])[tid]
    day = services.today(s)
    who = "you" if actor == "you" else "agent"
    steps: list[dict[str, Any]] = []
    effects: list[str] = []
    text = f"Quiz on {topic.title}: {sum(GRADE_POINTS[r['grade']] for r in results):g}/{len(results)} ({round(pct)}%)"

    log_id: int | None = None
    if body.count_as_practice:
        if level != Mastery.INTRODUCED:
            raise DomainError(
                f"A quiz counts as practice only for an Introduced topic; '{topic.title}' is "
                f"{Mastery(level).name.lower().replace('_', ' ')}. Record it without count_as_practice."
            )
        if pct < PASS_PCT:
            raise DomainError(
                f"A quiz counts as practice from {PASS_PCT}%; this one scored {round(pct)}%. "
                "Record it without count_as_practice."
            )
        from . import learner_log, undo  # both build on services

        new_log: int = services.submit_log(s, goal.id or 0, text, None, day)["log_id"]
        log_id = new_log
        steps.append({"kind": "log", "log_id": new_log})
        steps.append(undo.log_matches_before(s, new_log))
        evidence = f"{text}, counted as practice by the learner"
        if who == "you":
            level_in = learner_log.LevelIn(topic_id=tid, level=2, evidence_kind=EvidenceKind.QUIZ, evidence=evidence)
            learner_log.set_levels(s, new_log, [level_in])
        else:
            match = services.MatchIn(
                topic_id=tid,
                level=2,
                confidence=1.0,
                evidence=evidence,
                evidence_kind=EvidenceKind.QUIZ,
                learner_confirmed=True,
            )
            services.record_log_matches(s, new_log, [match])
        effects.append("raised to practiced")

    revision_id: int | None = None
    # A level raised just now starts a new ladder, so the quiz is not also a revision.
    if log_id is None and level >= Mastery.INTRODUCED and goal.paused_at is None:
        row, _ = revision.record(s, tid, revision.RevisionIn(recall=recall_for(pct), note=text), actor=actor, day=day)
        revision_id = row.id
        steps.append(revision.undo_spec([row.id or 0]))
        effects.append(f"revision ({row.recall})")

    marked: list[ItemCheck] = []
    if pct >= HALF_PCT:
        right = [q for q, r in zip(quiz.questions, results, strict=True) if r["grade"] == "right"]
        for kind in checks.KINDS:
            items = [q[kind] for q in right if q.get(kind)]
            marked += checks.add(s, topic, kind, list(dict.fromkeys(items)), day=day, evidence=text, set_by=who)
        if marked:
            steps.append({"kind": "checks", "ids": [m.id for m in marked]})
            effects.append(f"{len(marked)} item(s) marked")

    row = QuizAttempt(
        quiz_id=quiz_id,
        day=day,
        results=results,
        score_pct=pct,
        log_id=log_id,
        revision_id=revision_id,
        set_by=who,
    )
    s.add(row)
    s.flush()
    steps.append({"kind": "quiz_attempt", "id": row.id})
    key = {q["id"]: q for q in quiz.questions}
    return (
        {
            "attempt_id": row.id,
            "quiz_id": quiz_id,
            "topic_id": tid,
            "score_pct": round(pct),
            "summary": text,
            "results": [
                r | {"correct": key[r["question_id"]]["answer"], "explanation": key[r["question_id"]]["explanation"]}
                for r in results
            ],
            "effects": effects,
            "marked": [{"kind": m.kind, "item": m.item} for m in marked],
            "level": int(services.current_mastery(s, [tid])[tid]),
            "can_count_as_practice": log_id is None and level == Mastery.INTRODUCED and pct >= PASS_PCT,
        },
        {"kind": "multi", "steps": steps},
    )


# --- undo -------------------------------------------------------------------------------


def undo_new(quiz: Quiz) -> dict[str, Any]:
    return {"kind": "quiz_new", "id": quiz.id}


def remove_new(s: Session, spec: dict[str, Any]) -> str:
    quiz = s.get(Quiz, spec["id"])
    if quiz is None or quiz.removed_at is not None:
        return "The quiz was already gone."
    quiz.removed_at = utcnow()
    s.add(quiz)
    return f"Removed the quiz '{quiz.title}'."


def restore(s: Session, spec: dict[str, Any]) -> str:
    from datetime import datetime

    quiz = s.get(Quiz, spec["id"])
    if quiz is None:
        raise DomainError("That quiz no longer exists.")
    quiz.title, quiz.questions = spec["title"], spec["questions"]
    quiz.removed_at = datetime.fromisoformat(spec["removed_at"]) if spec["removed_at"] else None
    quiz.updated_at = utcnow()
    s.add(quiz)
    return f"The quiz '{quiz.title}' is back to how it was."


def void_attempt(s: Session, spec: dict[str, Any]) -> str:
    row = s.get(QuizAttempt, spec["id"])
    if row is None or row.voided_at is not None:
        return "The quiz result was already gone."
    row.voided_at = utcnow()
    row.log_id = None  # the log it made is deleted next (undo goes newest first)
    s.add(row)
    s.flush()
    return f"Removed the quiz result ({round(row.score_pct)}%)."


def delete_for_goal(s: Session, topic_ids: list[Any]) -> int:
    quizzes = list(s.exec(select(Quiz).where(col(Quiz.topic_id).in_(topic_ids))).all())
    ids = [q.id for q in quizzes]
    for a in s.exec(select(QuizAttempt).where(col(QuizAttempt.quiz_id).in_(ids))).all():
        s.delete(a)
    s.flush()
    for q in quizzes:
        s.delete(q)
    s.flush()
    return len(quizzes)


# --- Generate with AI -------------------------------------------------------------------

Chat = Callable[[list[llm.Message]], str]

SYSTEM = """You are the learner's study coach in the Learning Tracker. Your job now is to write a
short quiz on one topic, from the learner's own notes, so they can check what stayed.

You cannot call tools. The user message holds the topic (description, concepts, outcomes) and
the learner's note sheet. Follow the skill instructions:

{skill}

Rules the server enforces (a quiz that breaks one is refused and sent back to you):
- 3 to 10 questions.
- Every question checks one of the topic's concepts or outcomes: copy it word for word into
  "concept" or "outcome".
- A choice question has 2-5 different choices, and its answer is one of them word for word.
- A short question has a model answer of one to three sentences.

Reply with one JSON object and nothing else, in this shape:
{{
  "title": "Quiz: ...",
  "questions": [
    {{"kind": "choice", "prompt": "...", "choices": ["...", "..."], "answer": "...",
      "explanation": "Why, in one or two sentences", "concept": "...", "outcome": ""}},
    {{"kind": "short", "prompt": "...", "choices": [], "answer": "...", "explanation": "",
      "concept": "", "outcome": "..."}}
  ]
}}"""


def system_prompt() -> str:
    from .ai_plan import skill_instructions

    skill = skill_instructions(section="Write a quiz") or "Ask about what the notes explain, not trivia."
    return SYSTEM.format(skill=skill)


def build_context(s: Session, topic_id: int, notes_md: str) -> str:
    topic, _goal = _place(s, topic_id)
    if not notes_md.strip():
        raise DomainError(f"'{topic.title}' has no notes yet. Write the note sheet first; the quiz is built on it.")
    lines = [
        f"Topic: {topic.title}",
        f"Description: {topic.description}",
        "Concepts:",
        *[f"- {services.clean_text(c)}" for c in topic.concepts],
        "Outcomes:",
        *[f"- {services.clean_text(o)}" for o in topic.outcomes],
        "",
        "The learner's notes:",
        notes_md[:NOTES_CHARS],
    ]
    how = services.get_profile(s).how_i_learn.strip()
    if how:
        lines += ["", "The learner says about how they learn (follow it where it fits a quiz):", how]
    return "\n".join(lines)


def generate(topic_id: int, notes_md: str, model: str, chat: Chat | None = None) -> dict[str, Any]:
    """Ask the model for a quiz on the topic's notes and save it (actor "ai"). Refusals go back
    to the model to fix, as for Plan with AI. Returns the quiz (with its key)."""
    with session_scope() as s:
        context = build_context(s, topic_id, notes_md)
    send = chat or llm.chat
    messages: list[llm.Message] = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": context},
    ]
    problem = ""
    for _ in range(MAX_ATTEMPTS):
        reply = send(messages)
        try:
            body = QuizIn.model_validate(llm.parse_json(reply))
        except (ValueError, ValidationError) as exc:
            from .ai_plan import _validation_text

            problem = _validation_text(exc)
        else:
            try:
                with session_scope() as s:
                    quiz, _ = create(s, topic_id, body, actor="ai")
                    services.record_action(
                        s,
                        "generate_quiz",
                        f"Wrote '{quiz.title}' with {model}: {len(quiz.questions)} questions",
                        {"quiz_id": quiz.id, "topic_id": topic_id},
                        undo=undo_new(quiz),
                        actor="ai",
                    )
                    return quiz_dict(s, quiz)
            except DomainError as exc:
                problem = str(exc)
        messages += [
            {"role": "assistant", "content": reply},
            {
                "role": "user",
                "content": f"The server refused that quiz: {problem}\n"
                "Fix every problem and reply with the whole JSON object again, nothing else.",
            },
        ]
    raise llm.LLMError(f"The model's quiz was refused {MAX_ATTEMPTS} times. Last problem: {problem}")
