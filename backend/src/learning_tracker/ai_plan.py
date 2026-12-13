"""Plan today with a model API instead of an MCP agent.

Does what the `plan_day` workflow asks of an agent, in one request from the dashboard:
gather the candidates, defaults, pace and recent logs (get_plan_candidates), read the cited
sections of the top topics' resources (read_resource), hand all of it to the model with the
skill's "Plan a day" instructions, and save the result through `create_daily_plan`, the same
rules an agent meets. When the server refuses the plan, the model gets the refusal and tries
again, as an agent would.
"""

import contextvars
import json
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field, ValidationError
from sqlmodel import Session, col, select

from . import llm, services
from . import undo as undo_svc
from .config import get_settings
from .db import session_scope
from .models import LogEntry, PlanMode
from .services import BlockIn, DomainError, Text, clean_text

MAX_ATTEMPTS = 3
CANDIDATES = 6
READ_TOPICS = 3  # read the cited sections of this many top candidates
EXCERPT_CHARS = 2500
EXCERPTS_TOTAL = 12000
RECENT_LOGS = 3


class PlanRequest(BaseModel):
    """What the learner chose on the Today screen. Missing values come from their preferences."""

    hours: float | None = Field(default=None, gt=0, le=16)
    window: str = Field(default="", max_length=60, description="e.g. '19:00-21:00' or 'this evening'.")
    mode: PlanMode | None = None
    focus: str = Field(default="", max_length=500, description="Anything the learner wants today to cover.")
    replace: bool = False


class PlanExists(DomainError):
    """Today already has a plan and the learner did not ask to replace it."""


class PlanDraft(BaseModel):
    summary: Text = ""
    blocks: list[BlockIn] = Field(min_length=1)


Chat = Callable[[list[llm.Message]], str]


def skill_instructions(skill_dir: Path | None = None, section: str = "Plan a day") -> str:
    """A workflow of the skill (by default "Plan a day"), which agents follow too, so both work the same way."""
    path = (skill_dir or get_settings().skill_dir) / "references" / "workflows.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return ""
    start = text.find(f"## {section}")
    if start == -1:
        return ""
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else None].strip()


SYSTEM = """You are the learner's study coach in the Learning Tracker. Your job now is to plan
their day: the blocks they will work through today, each concrete enough to start on without
thinking.

You cannot call tools. The app has already done the lookups an agent would make: the user
message holds the result of get_plan_candidates (ranked topics with their description, concepts,
outcomes, approach and cited sources), the learner's choices for today, their recent logs, and
excerpts from read_resource for the top topics' cited sections, and `how_i_learn`, the
learner's own page on how they learn: follow it (block length, time of day, kinds of practice)
unless it breaks a rule below. Where the instructions below
say to call a tool, use that data instead. Where they say to ask the learner, use the defaults
given; never ask questions.

Follow the skill instructions:

{skill}

Rules the server enforces (a plan that breaks one is refused and sent back to you):
- Block minutes add up to hours x 60, within 10%.
- Every block of 15 minutes or more has 2-6 steps.
- Learn and revise blocks have at least one source.
- topic_id is one of the candidates' topic_id values (or null for a break or a review).
- A source url starts with http:// or https://. For an ingested resource give resource_id and
  section exactly as the candidates list them. Only cite links you are sure exist; otherwise
  name the book chapter or page without a url.
- start is "HH:MM" (24-hour) inside the window, or "" when there is no window.
- mode is one of: learn, practice, code, project, revise.

Reply with one JSON object and nothing else, in this shape:
{{
  "summary": "One or two sentences on the focus of the day.",
  "blocks": [
    {{
      "title": "The specific slice, not the topic name",
      "minutes": 50,
      "mode": "learn",
      "topic_id": 14,
      "start": "19:00",
      "steps": ["...", "..."],
      "sources": [{{"title": "...", "note": "pages or timestamps", "url": "", "resource_id": null, "section": null}}],
      "deliverable": "A checkable result",
      "reason": "One line on why this block today"
    }}
  ]
}}"""


def system_prompt(skill_dir: Path | None = None) -> str:
    skill = skill_instructions(skill_dir) or "Plan 2-6 blocks that go deeper than the roadmap text."
    return SYSTEM.format(skill=skill)


def build_context(s: Session, goal_id: int, req: PlanRequest) -> dict[str, Any]:
    """Everything an agent would look up before planning: candidates, choices, logs, readings."""
    services.check_not_paused(services.get_goal(s, goal_id))
    cands = services.plan_candidates(s, goal_id, limit=CANDIDATES)
    if cands["has_plan_today"] and not req.replace:
        raise PlanExists("Today already has a plan. Choose to replace it to make a new one.")
    defaults = cands["defaults"]
    hours = req.hours or defaults.get("hours")
    if not hours:
        raise DomainError("Say how many hours you have today.")
    mode = req.mode or PlanMode.MIXED
    goal = services.get_goal(s, goal_id)

    logs = s.exec(
        select(LogEntry)
        .where(LogEntry.goal_id == goal_id)
        .order_by(col(LogEntry.day).desc(), col(LogEntry.id).desc())
        .limit(RECENT_LOGS)
    ).all()

    readings: list[dict[str, Any]] = []
    budget = EXCERPTS_TOTAL
    for cand in cands["candidates"][:READ_TOPICS]:
        for src in cand["sources"]:
            if budget <= 0:
                break
            if src.get("resource_id") is None:
                continue
            try:
                part = services.read_resource(
                    s, src["resource_id"], src.get("section"), max_chars=min(EXCERPT_CHARS, budget)
                )
            except DomainError:
                continue
            text = part["text"][: min(EXCERPT_CHARS, budget)]
            budget -= len(text)
            readings.append(
                {
                    "topic_id": cand["topic_id"],
                    "resource_id": src["resource_id"],
                    "section": src.get("section"),
                    "title": src.get("title"),
                    "section_title": src.get("section_title"),
                    "text": text,
                }
            )

    return {
        "goal": {"id": goal_id, "title": goal.title, "target_date": cands["pace"]["target_date"]},
        "today": cands["today"],
        "learner_choices": {
            "hours": hours,
            "minutes_to_fill": round(hours * 60),
            "window": req.window or defaults.get("window") or "",
            "mode": mode.value,
            "level": defaults.get("level") or "",
            "focus": clean_text(req.focus),
        },
        "how_i_learn": services.get_profile(s).how_i_learn.strip()
        or "(The learner has not written their How I learn page yet.)",
        "pace": cands["pace"],
        "last_7_days": cands["last_7_days"],
        "recent_logs": [{"day": log.day.isoformat(), "hours": log.hours, "text": log.raw_text[:400]} for log in logs],
        "candidates": cands["candidates"],
        "readings": readings,
    }


def _user_message(ctx: dict[str, Any]) -> str:
    return (
        "Plan today for this learner. The data below is what the tools returned.\n\n"
        "```json\n" + json.dumps(ctx, ensure_ascii=False, indent=1) + "\n```"
    )


def plan_today(goal_id: int, req: PlanRequest, chat: Chat | None = None) -> dict[str, Any]:
    """Ask the model for today's plan and save it. Returns the saved plan (as plan_dict)."""
    with session_scope() as s:
        ctx = build_context(s, goal_id, req)
    return _generate(goal_id, req, ctx, chat)


def _generate(goal_id: int, req: PlanRequest, ctx: dict[str, Any], chat: Chat | None = None) -> dict[str, Any]:
    send = chat or llm.chat
    choices = ctx["learner_choices"]
    messages: list[llm.Message] = [
        {"role": "system", "content": system_prompt()},
        {"role": "user", "content": _user_message(ctx)},
    ]
    problem = ""
    for _ in range(MAX_ATTEMPTS):
        reply = send(messages)
        try:
            draft = PlanDraft.model_validate(llm.parse_json(reply))
        except (ValueError, ValidationError) as exc:
            problem = _validation_text(exc)
        else:
            try:
                with session_scope() as s:
                    before = undo_svc.plan_before(s, goal_id, None)
                    plan = services.create_daily_plan(
                        s,
                        goal_id,
                        choices["hours"],
                        draft.blocks,
                        PlanMode(choices["mode"]),
                        choices["window"],
                        choices["level"],
                        draft.summary,
                        replace=req.replace,
                    )
                    result = services.plan_dict(s, plan)
                    services.record_action(
                        s,
                        "plan_with_ai",
                        f"{'Replaced plan for' if before['previous'] else 'Planned'} {result['day']} with "
                        f"{get_settings().llm_model}: {len(draft.blocks)} blocks, {choices['hours']:g}h",
                        {"goal_id": goal_id, "plan_id": plan.id},
                        undo=before,
                        actor="ai",
                    )
                    return result
            except DomainError as exc:
                problem = str(exc)
        messages += [
            {"role": "assistant", "content": reply},
            {
                "role": "user",
                "content": f"The server refused that plan: {problem}\n"
                "Fix every problem and reply with the whole JSON object again, nothing else.",
            },
        ]
    raise llm.LLMError(f"The model's plan was refused {MAX_ATTEMPTS} times. Last problem: {problem}")


def _validation_text(exc: Exception) -> str:
    if isinstance(exc, ValidationError):
        parts = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()[:8]]
        return "the JSON does not match the shape: " + "; ".join(parts)
    return f"{exc}. Reply with only the JSON object."


# --- background jobs ------------------------------------------------------------
# A model can take minutes. The dashboard starts a job and goes on; the saved plan reaches it
# through the usual live update (record_action), and the job's status says when it is done.


@dataclass
class Job:
    goal_id: int
    replace: bool
    status: str = "running"  # running | done | failed
    error: str = ""
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    finished_at: datetime | None = None
    thread: threading.Thread | None = field(default=None, repr=False)

    def as_dict(self) -> dict[str, Any]:
        return {
            "goal_id": self.goal_id,
            "status": self.status,
            "replace": self.replace,
            "error": self.error,
            "started_at": self.started_at.isoformat(),
            "finished_at": self.finished_at.isoformat() if self.finished_at else None,
        }


class JobRunning(DomainError):
    """A plan for this goal is already being made."""


# One job per goal of each account: goal ids repeat across accounts, so the key holds the space too.
_jobs: dict[tuple[str, int], Job] = {}
_jobs_lock = threading.Lock()


def _key(goal_id: int) -> tuple[str, int]:
    return str(get_settings().data_dir), goal_id


def job_status(goal_id: int) -> dict[str, Any] | None:
    with _jobs_lock:
        job = _jobs.get(_key(goal_id))
        return job.as_dict() if job else None


def start_job(goal_id: int, req: PlanRequest, chat: Chat | None = None) -> Job:
    """Check the request now (fast errors), then let the model work in a background thread."""
    if chat is None and not get_settings().llm_base_url:
        raise llm.LLMNotConfigured(llm.NOT_CONFIGURED)
    with _jobs_lock:
        current = _jobs.get(_key(goal_id))
        if current and current.status == "running":
            raise JobRunning("A plan for this goal is already being made. It will appear when it's ready.")
        with session_scope() as s:
            ctx = build_context(s, goal_id, req)
        job = Job(goal_id=goal_id, replace=req.replace)
        _jobs[_key(goal_id)] = job

    def run() -> None:
        try:
            _generate(goal_id, req, ctx, chat)
        except Exception as exc:  # report every failure to the learner instead of losing it
            error = str(exc) if isinstance(exc, (llm.LLMError, DomainError)) else f"Unexpected error: {exc}"
            with _jobs_lock:
                job.status, job.error, job.finished_at = "failed", error, datetime.now(UTC)
            _notify_dashboard()
            return
        with _jobs_lock:
            job.status, job.finished_at = "done", datetime.now(UTC)
        _notify_dashboard()

    # The thread works in this account's data space, like the request that started it.
    context = contextvars.copy_context()
    job.thread = threading.Thread(target=context.run, args=(run,), name=f"plan-with-ai-{goal_id}", daemon=True)
    job.thread.start()
    return job


def _notify_dashboard() -> None:
    """Wake the dashboard's live stream so it shows a failed job without waiting for a poll."""
    with session_scope() as s:
        services.bump_revision(s)
