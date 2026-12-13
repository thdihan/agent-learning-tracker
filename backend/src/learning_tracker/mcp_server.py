"""The Learning MCP server: the only way an agent changes the tracker.

Tools stay thin: rules live in services.py, and every write calls services.record_action
so the dashboard refreshes.
"""

from datetime import date
from typing import Any

import anyio
from mcp.server.mcpserver import MCPServer
from sqlmodel import col, select

from . import checks, progress, services
from . import dates as dates_svc
from . import focus as focus_svc
from . import notes as notes_svc
from . import quiz as quiz_svc
from . import replan as replan_svc
from . import review as review_svc
from . import revision as revision_svc
from . import undo as undo_svc
from .config import current_settings
from .db import session_scope
from .models import ActionLog, BlockStatus, PlanMode, Recall, SuggestionStatus, SuggestionType
from .notes_repo import CurrentNotesRepo
from .prompts import PROMPTS


def services_title(s: Any, topic_id: int) -> str:
    from .models import Topic

    topic = s.get(Topic, topic_id)
    return topic.title if topic else f"topic {topic_id}"


INSTRUCTIONS = """\
You are the learner's study coach. They talk to you; a live dashboard shows everything you
change through these tools. The full playbook is the learning-tracker skill (resource
skill://learning-tracker/SKILL.md). Rules:
- Start with get_overview: one call for the date, preferences, goals, today's plan, waiting
  proposals and unread inbox files.
- Prefer the one-call tools: ingest_resources (many sources, or ["inbox:*"]), draft_roadmap
  (goal + resources + roadmap, or a revision with goal_id), submit_log with matches (log and
  match together).
- A roadmap is JSON: modules[] (title, description, milestone) > sections[] (title,
  description) > optional subsections[] > topics[]. Topics are atomic: one thing to learn,
  at most 2 h (one day). Every topic needs a description, 3+ concepts to understand,
  checkable outcomes and an approach (order, which section to read, exercises); sections only
  group. Split anything bigger into sibling topics; every module needs a milestone. A link or
  "see chapter 1" is a source, never the topic. activate_goal refuses until draft_roadmap
  reports no gaps. Turn a learner's messy outline into this shape; never leave a topic vague.
- A YouTube link: ingest_resources reads the video's details, chapters and a timestamped
  transcript (section 0 is "About this video"; each section's ref is a time range). Read every
  section before designing, name topics for what is taught, cite the time range in the source
  note and link the moment (https://youtu.be/<id>?t=<seconds>) in the approach. See the
  roadmap_from_video prompt.
- Focuses are the learner's short-term goals: any module, section or topic they pick, with no
  daily deadline. Ticking a topic off (complete_focus_item) records mastery at once, so the
  roadmap moves. A topic can come back in a later focus for another round, one level higher.
  create_focus waits as "proposed" unless the learner asked for it in this conversation.
- Never invent progress. Mastery changes only from the learner's own logs or what they tell
  you they finished; ask before counting any match below 0.7 confidence.
- A topic is often half done. With each log match, name only the concepts the log covers and
  the outcomes it shows (concepts, outcomes); the roadmap shows the rest as still open, and
  applied (3) needs every outcome met. For logs from before, or when the learner asks to
  re-check, use mark_topic_items with the log's own words.
- The learner decides: activate a roadmap, resolve a proposal, delete a goal or undo only after
  their explicit yes in this conversation. Active goals change only through propose_goal_change.
- Plan a session (a day plan) with get_plan_candidates, then create_daily_plan; prefer the
  next topics of an active focus. Ask only for what is missing.
  Go beyond the roadmap text: read the topic's sources and give each block concrete steps and
  exact sources (chapter and pages, timestamps, docs links).
- Suggest, don't impose: new topics, sections and better sources go to the learner as
  proposals (propose_goal_change); ingest a suggested resource before citing it.
- The learner can have several roadmaps (goals). Their daily hours are shared: get_overview's
  day_budget and get_plan_candidates' defaults.hours say what is left today. Paused goals
  (pause_goal) get no plans. Ask which roadmap a log or plan is for when it is not clear.
- For "how am I doing?", use get_progress_report and speak to pace against the target date.
- Spaced revision: learned topics come back after 1, 3, 7, 21 and 60 days. get_overview shows
  revisions_due; due topics are "revise" candidates in get_plan_candidates. A log match at a
  topic's current level counts as a revision; otherwise record_revision from the learner's words.
- Quizzes: write them from the topic's notes (create_quiz, 3-10 questions, each tied to a
  concept or outcome). Quiz the learner one question at a time; they grade their own short
  answers. record_quiz_attempt only after they agree: it counts as a revision and marks items.
- Dates: goals, modules and focuses may have target dates. get_overview's dates lists what is due
  in the next 14 days or overdue and how many things need a date. Suggest dates from get_timeline
  (hours left against the learner's weekly hours), and set_target_dates only after they agree.
- Re-plan: when get_overview shows replan_offer on a goal (behind its target date), offer once:
  get_replan_options gives both ways back (move the date, or cut not-started topics) with the
  coverage impact. The learner picks; propose it with propose_goal_change kind "replan".
- How I learn: profile.how_i_learn is the learner's own page on how they learn. Follow it when
  you plan, quiz or suggest. add_learning_note adds one line to it, only after they agreed.
- Weekly review: when get_overview shows weekly_review_due, offer one. get_weekly_review, then
  save_weekly_review with a summary drawn only from its moved and stuck sections and 1-3 next
  actions. On a first snapshot, compare nothing. Ask the learner for a reflection; they write it.
- The learner can also edit everything by hand on the dashboard (actions by "you" in
  get_action_log). Read the current state before writing; never undo or overwrite their
  edits without asking.
- Keep replies short: the dashboard shows the details.
"""


def build_server() -> MCPServer:
    mcp = MCPServer(name="learning-tracker", title="Learning Tracker", instructions=INSTRUCTIONS, version="0.1.0")
    settings = current_settings  # follows the account of each request
    notes = CurrentNotesRepo()

    @mcp.tool()
    def get_learner_profile() -> dict[str, Any]:
        """The learner's preferences: default daily hours, time window, preferred modes, level, notes."""
        with session_scope() as s:
            return services.get_profile(s).model_dump(mode="json")

    @mcp.tool()
    def get_overview() -> dict[str, Any]:
        """Start here. One call for the whole context: today's date in the learner's time zone, their
        preferences, every goal (status, coverage, hours, target date, missing detail on drafts, today's
        plan and logs, proposals waiting), inbox files not read yet and the last changes."""
        with session_scope() as s:
            return services.overview(s, settings.inbox_dir)

    @mcp.tool()
    def draft_roadmap(
        title: str,
        modules: list[services.ModuleIn],
        goal_id: int | None = None,
        description: str = "",
        target_date: date | None = None,
        hours_per_week: float | None = None,
        resource_ids: list[int] | None = None,
    ) -> dict[str, Any]:
        """Create a draft goal with its whole roadmap in one call, or revise a draft (pass goal_id).

        Does create_goal + link_resources_to_goal + set_goal_structure together, as one undoable step.
        modules is JSON: [{title, description, milestone, sections: [{title, description, topics: [...],
        subsections: [{title, topics: [...]}]}]}]. Each topic is atomic (at most 2 h) and carries the
        learning content itself (description, 3+ concepts, outcomes, approach), not just a link.
        Returns the goal id, an outline to show the learner, and gaps still to fix. Activate with
        activate_goal after they approve.
        """
        with session_scope() as s:
            ids = resource_ids or []
            if goal_id is None:
                goal = services.create_goal(s, title, description, target_date, hours_per_week)
                gid = goal.id or 0
                undo: dict[str, Any] = {"kind": "draft", "goal_id": gid}
            else:
                goal = services.get_goal(s, goal_id)
                gid = goal_id
                if goal.status != "draft":
                    raise services.DomainError(
                        "This goal is active: changes must be proposed with propose_goal_change."
                    )
                undo = {"kind": "multi", "steps": [undo_svc.links_before(s, ids), undo_svc.structure_before(s, gid)]}
                goal.title, goal.description = title, description or goal.description
                goal.target_date = target_date or goal.target_date
                goal.hours_per_week = hours_per_week or goal.hours_per_week
                s.add(goal)
            if ids:
                services.link_resources(s, gid, ids)
            counts = services.set_goal_structure(s, gid, modules)
            services.record_action(
                s,
                "draft_roadmap",
                f"{'Drafted' if goal_id is None else 'Revised'} roadmap for '{title}': "
                f"{counts['modules']} modules, {counts['topics']} topics",
                {"goal_id": gid, "modules": counts["modules"], "topics": counts["topics"]},
                undo=undo,
            )
            return {
                "goal_id": gid,
                "status": "draft",
                **counts,
                "outline": services.roadmap_outline(s, gid),
                "next_step": "Show the learner the outline and ask for changes; activate_goal once they approve."
                if not counts["gaps"]
                else "Fix the gaps (call draft_roadmap again with goal_id) before showing the learner.",
            }

    @mcp.tool()
    def update_preferences(changes: services.ProfileIn) -> dict[str, Any]:
        """Update the learner's saved preferences. Only the fields you pass change. How I learn
        (how_i_learn) is the learner's own page: add to it with add_learning_note instead."""
        if changes.how_i_learn is not None:
            raise services.DomainError(
                "How I learn is the learner's page: add one line with add_learning_note after they agreed."
            )
        with session_scope() as s:
            before = undo_svc.profile_before(s, changes)
            profile = services.update_profile(s, changes)
            services.record_action(
                s,
                "update_preferences",
                "Updated learner preferences",
                changes.model_dump(exclude_none=True),
                undo=before,
            )
            return profile.model_dump(mode="json")

    @mcp.tool()
    def list_goals() -> list[dict[str, Any]]:
        """All goals with status (draft or active) and overall coverage."""
        with session_scope() as s:
            return [
                {
                    "id": g.id,
                    "title": g.title,
                    "status": g.status,
                    "coverage_pct": services.goal_tree(s, g.id or 0)["coverage_pct"],
                }
                for g in services.list_goals(s)
            ]

    @mcp.tool()
    def create_goal(
        title: str,
        description: str = "",
        target_date: date | None = None,
        hours_per_week: float | None = None,
    ) -> dict[str, Any]:
        """Create a learning goal as a draft. Then add its roadmap with set_goal_structure."""
        with session_scope() as s:
            goal = services.create_goal(s, title, description, target_date, hours_per_week)
            services.record_action(
                s,
                "create_goal",
                f"Created goal '{title}'",
                {"goal_id": goal.id},
                undo={"kind": "goal", "goal_id": goal.id},
            )
            return {"id": goal.id, "title": goal.title, "status": goal.status}

    @mcp.tool()
    def set_goal_structure(goal_id: int, modules: list[services.ModuleIn]) -> dict[str, Any]:
        """Replace a DRAFT goal's roadmap: modules > sections > optional subsections > atomic topics.

        Write the learning content itself, not pointers: every topic needs a description, at least 3
        concepts to understand, at least one checkable outcome and an approach (how to proceed: order,
        which section to read, exercises). Sections only group topics (title, optional description) and
        nest two levels at most. A topic is at most 2 h (one day's plan): split bigger ones into
        several topics. Each module needs a milestone. Sources say where to study; they do not replace
        the content. Returns gaps: what is still missing. activate_goal refuses while gaps remain, so
        fix them and call again.
        Refused for active goals (those change only through learner-approved proposals).
        """
        with session_scope() as s:
            before = undo_svc.structure_before(s, goal_id)
            counts = services.set_goal_structure(s, goal_id, modules)
            title = services.get_goal(s, goal_id).title
            services.record_action(
                s,
                "set_goal_structure",
                f"Drafted roadmap for '{title}': {counts['modules']} modules, {counts['topics']} topics",
                {"goal_id": goal_id, **counts},
                undo=before,
            )
            return counts

    @mcp.tool()
    def activate_goal(goal_id: int, learner_approved: bool) -> dict[str, Any]:
        """Make a draft goal active. Call only after the learner explicitly approved the roadmap."""
        if not learner_approved:
            raise services.DomainError("Show the roadmap to the learner and get their approval first.")
        with session_scope() as s:
            was_draft = services.get_goal(s, goal_id).status == "draft"
            goal = services.activate_goal(s, goal_id)
            services.record_action(
                s,
                "activate_goal",
                f"Activated goal '{goal.title}'",
                {"goal_id": goal_id},
                undo={"kind": "activation", "goal_id": goal_id}
                if was_draft
                else undo_svc.none("It was already active."),
            )
            return {"id": goal.id, "status": goal.status, "version": goal.version}

    @mcp.tool()
    def pause_goal(goal_id: int, paused: bool, learner_approved: bool) -> dict[str, Any]:
        """Pause an active goal (paused=true) or resume it (paused=false). A paused goal keeps its
        roadmap, progress and notes but gets no daily plans, so the learner's daily hours go to their
        other goals. Call only after the learner asked for it in this conversation."""
        if not learner_approved:
            raise services.DomainError("Pause or resume a goal only when the learner asked for it.")
        with session_scope() as s:
            before = undo_svc.pause_before(s, goal_id)
            goal = services.pause_goal(s, goal_id, paused)
            services.record_action(
                s,
                "pause_goal",
                f"{'Paused' if paused else 'Resumed'} goal '{goal.title}'",
                {"goal_id": goal_id, "paused": paused},
                undo=before,
            )
            return {"id": goal.id, "title": goal.title, "paused": goal.paused_at is not None}

    @mcp.tool()
    def delete_goal(goal_id: int, confirm_title: str, learner_confirmed: bool) -> dict[str, Any]:
        """Permanently delete a goal: its roadmap, versions, plans, logs and the mastery they recorded,
        proposals, progress history and note sheets. Resources stay in the library, unlinked. Notes
        stay recoverable in the notes git history. This cannot be undone with undo_last_action.

        Before calling, tell the learner exactly what will go (get_progress_snapshot has the counts)
        and get an explicit yes for this goal in this conversation. confirm_title: the goal's title.
        """
        if not learner_confirmed:
            raise services.DomainError("Tell the learner what will be deleted and get their explicit yes first.")
        with session_scope() as s:
            result = notes_svc.delete_goal_with_notes(s, notes, goal_id, confirm_title)
            d = result["deleted"]
            services.record_action(
                s,
                "delete_goal",
                f"Deleted goal '{result['title']}' ({d['topics']} topics, {d['logs']} logs, {d['notes']} note sheets)",
                result,
                undo=undo_svc.none("A deleted goal cannot be restored. Its notes are still in the notes git history."),
            )
            return result

    @mcp.tool()
    def get_goal_tree(goal_id: int, detail: bool = False) -> dict[str, Any]:
        """A goal's modules and topics with ids, hours, mastery level (0-3), sources, and coverage per
        module and overall. detail=true adds each topic's description, concepts, outcomes and approach,
        and each module's guide (use it when reviewing or deepening the roadmap)."""
        with session_scope() as s:
            return services.goal_tree(s, goal_id, detail)

    @mcp.tool()
    def get_progress_snapshot(goal_id: int) -> dict[str, Any]:
        """Coverage, hours covered, topic counts per mastery level, next unstarted topics and today's gain."""
        with session_scope() as s:
            return services.progress_snapshot(s, goal_id)

    @mcp.tool()
    def get_plan_candidates(goal_id: int, limit: int = 8) -> dict[str, Any]:
        """Everything needed to plan a day: ranked topic candidates with a reason each, the learner's
        default hours, window and modes, the last 7 days of logged hours, pace against the target date,
        and whether a plan for today already exists.

        Candidates come in this order: gaps (skipped earlier topics), topics stuck at introduced for
        7+ days, the next unstarted topics, then topics to deepen.
        """
        with session_scope() as s:
            return services.plan_candidates(s, goal_id, limit)

    @mcp.tool()
    def create_daily_plan(
        goal_id: int,
        hours: float,
        blocks: list[services.BlockIn],
        mode: PlanMode = PlanMode.MIXED,
        window: str = "",
        level: str = "",
        summary: str = "",
        day: date | None = None,
        replace: bool = False,
    ) -> dict[str, Any]:
        """Save the day's plan as ordered, time-boxed blocks, each with a concrete deliverable.

        Plan in more detail than the roadmap: read the topic's sources (read_resource) and break
        today's slice into steps the learner can start on without thinking (which sub-concepts,
        what to read or watch, the exact exercise). Every block of 15+ minutes needs 2-6 steps;
        learn and revise blocks need sources: book chapter and pages, video timestamps, a docs URL,
        or an ingested resource and section. You may cite good material beyond the roadmap.

        Block minutes must add up to hours * 60 within 10%. One plan per goal and day: if one exists,
        ask the learner, then pass replace=true. day defaults to the learner's today (up to 7 days ahead).
        summary is one or two sentences on the focus of the day.
        """
        with session_scope() as s:
            before = undo_svc.plan_before(s, goal_id, day)
            plan = services.create_daily_plan(s, goal_id, hours, blocks, mode, window, level, summary, day, replace)
            result = services.plan_dict(s, plan)
            over = services.budget_warning(s, goal_id, hours, plan.day)
            if over:
                result["budget_warning"] = over + " Tell the learner."
            services.record_action(
                s,
                "create_daily_plan",
                f"{'Replaced plan for' if replace else 'Planned'} {result['day']}: "
                f"{len(blocks)} blocks, {hours:g}h, {mode.value}",
                {"goal_id": goal_id, "plan_id": plan.id},
                undo=before,
            )
            return result

    @mcp.tool()
    def get_plan(goal_id: int, day: date | None = None) -> dict[str, Any] | None:
        """The plan for a day (default: the learner's today) with block status, or null if there is none."""
        with session_scope() as s:
            return services.get_plan(s, goal_id, day)

    @mcp.tool()
    def update_plan_block(block_id: int, status: BlockStatus, note: str | None = None) -> dict[str, Any]:
        """Mark a plan block done, skipped or back to todo, with an optional note from the learner.

        This does not change mastery: progress counts only from logs.
        """
        with session_scope() as s:
            before = undo_svc.block_before(s, block_id)
            block = services.update_plan_block(s, block_id, status, note)
            services.record_action(
                s, "update_plan_block", f"Marked '{block.title}' {status.value}", {"block_id": block_id}, undo=before
            )
            return {"id": block.id, "status": block.status, "note": block.note}

    @mcp.tool()
    def submit_log(
        goal_id: int,
        raw_text: str,
        hours: float | None = None,
        day: date | None = None,
        matches: list[services.MatchIn] | None = None,
    ) -> dict[str, Any]:
        """Store the learner's learning log verbatim (their words, not your summary) for an active goal.

        day defaults to the learner's today. Returns the goal's leaf topics with their current mastery:
        match the log against them and call record_log_matches. If you already know the matches (from
        get_goal_tree, and the learner confirmed any below 0.7 confidence), pass them as matches to log
        and record in one call; if a match breaks a rule, nothing is stored and the error says why.
        Each match names the concepts the log covers and the outcomes it shows (see record_log_matches).
        """
        if matches:
            with session_scope() as s:
                result = services.submit_log(s, goal_id, raw_text, hours, day)
                log_id = result["log_id"]
                matches_before = undo_svc.log_matches_before(s, log_id)
                applied = services.record_log_matches(s, log_id, matches)
                hours_txt = f", {hours:g}h" if hours else ""
                n = len(applied["applied"])
                services.record_action(
                    s,
                    "submit_log",
                    f"Logged {result['day']}{hours_txt}: {n} topic{'s' if n != 1 else ''} moved up, coverage "
                    f"{applied['coverage_before']:g}% → {applied['coverage_after']:g}%",
                    {"goal_id": goal_id, "log_id": log_id, "applied": applied["applied"]},
                    undo={"kind": "multi", "steps": [{"kind": "log", "log_id": log_id}, matches_before]},
                )
                return {"log_id": log_id, "day": result["day"], **applied}
        with session_scope() as s:
            result = services.submit_log(s, goal_id, raw_text, hours, day)
            hours_txt = f", {hours:g}h" if hours else ""
            services.record_action(
                s,
                "submit_log",
                f"Logged {result['day']}{hours_txt}",
                {"goal_id": goal_id, "log_id": result["log_id"]},
                undo={"kind": "log", "log_id": result["log_id"]},
            )
            return result

    @mcp.tool()
    def record_log_matches(log_id: int, matches: list[services.MatchIn]) -> dict[str, Any]:
        """Apply the topics a log shows as mastery changes, and update coverage.

        Levels: 1 introduced (read or watched), 2 practiced (exercises, small code), 3 applied
        (used in a project or taught it). A log raises a topic one level at most, except project
        evidence. Matches below 0.7 confidence need learner_confirmed=true. If any match breaks a
        rule nothing is applied and the error lists every problem. Call again on the same log to
        add matches the learner confirmed later.

        Per match, list the topic's concepts the log covers (concepts) and the outcomes it shows
        (outcomes), copied from the topic; leave out the rest, so the roadmap shows them as still
        open. Level 3 needs every outcome met. The result's still_open lists what remains.
        """
        with session_scope() as s:
            before = undo_svc.log_matches_before(s, log_id)
            result = services.record_log_matches(s, log_id, matches)
            n = len(result["applied"])
            gained = result["today"]["coverage_delta_pct"]
            services.record_action(
                s,
                "record_log_matches",
                f"Matched log {log_id}: {n} topic{'s' if n != 1 else ''} moved up, coverage "
                f"{result['coverage_before']:g}% → {result['coverage_after']:g}% ({gained:+g} today)",
                {"log_id": log_id, "applied": result["applied"]},
                undo=before,
            )
            return result

    @mcp.tool()
    def mark_topic_items(
        log_id: int, topic_id: int, evidence: str, concepts: list[str] | None = None, outcomes: list[str] | None = None
    ) -> dict[str, Any]:
        """Mark a topic's concepts covered and outcomes met from a log already stored: for logs matched
        before marks existed, or a match that left them out. evidence quotes the log's own words.
        Use it when the learner asks to re-check past logs (list_logs, then one call per topic).
        It only marks items done; the learner unmarks by hand. Undo reverts it.
        """
        with session_scope() as s:
            result = checks.mark_items_from_log(s, log_id, topic_id, concepts or [], outcomes or [], evidence)
            ids = result.pop("ids")
            n = len(ids)
            services.record_action(
                s,
                "mark_topic_items",
                f"Marked {n} item{'s' if n != 1 else ''} of '{result['path']}' from log {log_id}",
                {"log_id": log_id, "topic_id": topic_id, "marked": result["marked"]},
                undo=checks.undo_spec(ids) if ids else undo_svc.none("Those items were marked already."),
            )
            return result

    @mcp.tool()
    def list_logs(goal_id: int, limit: int = 10) -> list[dict[str, Any]]:
        """Recent logs for a goal, newest first, with the mastery changes each caused and its match status."""
        with session_scope() as s:
            return services.list_logs(s, goal_id, limit)

    @mcp.tool()
    def get_log(log_id: int) -> dict[str, Any]:
        """One log with its text, status (waiting or matched), matches and coverage before and after."""
        with session_scope() as s:
            return services.get_log(s, log_id)

    @mcp.tool()
    def propose_goal_change(
        goal_id: int,
        title: str,
        reason: str,
        kind: SuggestionType,
        changes: list[services.ChangeOp],
        source: str = "",
        learner_requested: bool = False,
    ) -> dict[str, Any]:
        """Propose a change to an ACTIVE goal's roadmap for the learner to approve. Nothing changes yet.

        kind: new (topics beyond the goal), deepen (go deeper, usually a section of smaller topics), gap
        (a missing prerequisite), adjust (estimates, renames, removals), replan (behind pace: see
        get_replan_options). changes is a list of operations:
        add_module (with sections), add_section (a section of topics, optionally a subsection),
        add_topic (into a section via section_id, optionally after a sibling), edit_topic (title,
        description, est_hours, concepts, outcomes, approach, sources; a section takes only title and
        description), remove_topic (a topic or a whole section; soft: history is kept) and
        set_target_date (move the goal's target date, for a re-plan). To suggest a
        better source, ingest it first, then edit_topic with its sources.
        reason: one or two sentences tied to the learner's own logs or goals. source: what prompted it, e.g. "log 12".
        New topics need the same detail as in set_goal_structure (description, 3+ concepts, outcomes,
        approach; new modules a milestone). To deepen a thin topic, edit_topic it, or add a section of
        smaller topics beside it.
        Returns the readable change list and the coverage impact: show both to the learner and ask.
        At most 3 proposals wait at once. A title the learner rejected is refused unless they asked
        for it themselves (learner_requested=true).
        """
        with session_scope() as s:
            proposal = services.propose_goal_change(s, goal_id, title, reason, kind, changes, source, learner_requested)
            services.record_action(
                s,
                "propose_goal_change",
                f"Proposed '{title}' for your approval",
                {"proposal_id": proposal.id},
                undo={"kind": "proposal", "proposal_id": proposal.id},
            )
            return services.proposal_dict(proposal)

    @mcp.tool()
    def list_proposals(goal_id: int | None = None, status: SuggestionStatus | None = None) -> list[dict[str, Any]]:
        """Proposals, newest first. status: proposed (waiting), approved or rejected."""
        with session_scope() as s:
            return services.list_proposals(s, goal_id, status)

    @mcp.tool()
    def resolve_proposal(proposal_id: int, approve: bool, learner_confirmed: bool, note: str = "") -> dict[str, Any]:
        """Apply the learner's decision on a proposal. approve=true applies it as a new goal version.

        Call only after the learner explicitly said yes or no to this proposal in this conversation,
        and pass learner_confirmed=true. note: their reason, especially for a rejection.
        """
        if not learner_confirmed:
            raise services.DomainError("Show the proposal to the learner and get their decision first.")
        with session_scope() as s:
            proposal = services.resolve_proposal(s, proposal_id, approve, note)
            verb = (
                f"Approved '{proposal.title}' (v{proposal.goal_version})" if approve else f"Rejected '{proposal.title}'"
            )
            services.record_action(
                s, "resolve_proposal", verb, {"proposal_id": proposal_id}, undo=undo_svc.resolution(proposal)
            )
            return services.proposal_dict(proposal)

    @mcp.tool()
    def get_goal_history(goal_id: int) -> list[dict[str, Any]]:
        """The goal's versions, newest first: what changed in each and the coverage before and after."""
        with session_scope() as s:
            return services.goal_history(s, goal_id)

    @mcp.tool()
    def list_inbox() -> list[dict[str, Any]]:
        """Files the learner dropped into the data/inbox folder (PDF, EPUB, Markdown, text, HTML).

        Ingest one with ingest_resource(source="inbox:<name>"). resource_id is set if it already was.
        """
        with session_scope() as s:
            return services.inbox_files(s, settings.inbox_dir)

    async def ingest_one(source: str, goal_id: int | None, title: str) -> dict[str, Any]:
        max_bytes = settings.max_resource_mb * 1_000_000
        extracted, location = await anyio.to_thread.run_sync(
            services.extract_source, source, settings.inbox_dir, max_bytes, settings.allow_private_urls
        )
        with session_scope() as s:
            before = undo_svc.resource_before(s, location)
            resource = services.store_resource(s, extracted, location, goal_id, title)
            services.record_action(
                s,
                "ingest_resource",
                f"Read {resource.kind} '{resource.title}' ({resource.words:,} words, {len(resource.outline)} sections)",
                {"resource_id": resource.id, "location": location},
                undo=before or {"kind": "resource", "resource_id": resource.id},
            )
            return services.resource_dict(resource, with_outline=True)

    @mcp.tool()
    async def ingest_resource(source: str, goal_id: int | None = None, title: str = "") -> dict[str, Any]:
        """Read a resource into the tracker so you can outline, read and search it.

        source: an http(s) link (article, docs page, PDF, EPUB, text, or a YouTube video: its details,
        chapters and timestamped transcript)
        or "inbox:<file name>" from list_inbox. Ingesting the same source again refreshes it.
        Returns the resource with its outline (sections with index, title, level and page or chapter
        ref). Read sections with read_resource; cite them in topics as sources.
        """
        return await ingest_one(source, goal_id, title)

    @mcp.tool()
    async def ingest_resources(sources: list[str], goal_id: int | None = None) -> dict[str, Any]:
        """Read several resources in one call: links and "inbox:<file>" names, or ["inbox:*"] for every
        inbox file not read yet. One that fails does not stop the rest. Returns each resource's id,
        title and outline, and the failures with their reason."""
        if "inbox:*" in sources:
            with session_scope() as s:
                waiting = [f["source"] for f in services.inbox_files(s, settings.inbox_dir) if f["resource_id"] is None]
            sources = [x for x in sources if x != "inbox:*"]
            sources = waiting + [x for x in sources if x not in waiting]
        read: list[dict[str, Any]] = []
        failed: list[dict[str, str]] = []
        for source in sources:
            try:
                read.append(await ingest_one(source, goal_id, ""))
            except Exception as exc:  # report and continue: one bad link must not block the rest
                failed.append({"source": source, "error": str(exc)})
        return {"read": read, "failed": failed}

    @mcp.tool()
    def add_text_resource(title: str, text: str, goal_id: int | None = None) -> dict[str, Any]:
        """Save text the learner pasted (a syllabus, course outline, notes) as a resource.

        Markdown headings become sections.
        """
        from .ingest import Extracted, sections_from_markdown

        if not text.strip():
            raise services.DomainError("The text is empty.")
        extracted = Extracted(kind="text", title=title, sections=sections_from_markdown(text, default_title=title))
        with session_scope() as s:
            resource = services.store_resource(s, extracted, "", goal_id, title)
            services.record_action(
                s,
                "add_text_resource",
                f"Saved pasted text '{title}' ({resource.words:,} words)",
                {"resource_id": resource.id},
                undo={"kind": "resource", "resource_id": resource.id},
            )
            return services.resource_dict(resource, with_outline=True)

    @mcp.tool()
    def list_resources(goal_id: int | None = None) -> list[dict[str, Any]]:
        """Ingested resources, newest first (all, or those linked to a goal)."""
        with session_scope() as s:
            return services.list_resources(s, goal_id)

    @mcp.tool()
    def get_resource_outline(resource_id: int) -> dict[str, Any]:
        """A resource's sections (index, title, level, page or chapter ref, words)."""
        with session_scope() as s:
            return services.resource_dict(services.get_resource(s, resource_id), with_outline=True)

    @mcp.tool()
    def read_resource(
        resource_id: int, section: int | None = None, from_chunk: int | None = None, max_chars: int = 8000
    ) -> dict[str, Any]:
        """Read a resource's text from a section (outline index) or a chunk position, up to max_chars.

        If next_chunk is set there is more: call again with from_chunk=next_chunk.
        """
        with session_scope() as s:
            return services.read_resource(s, resource_id, section, from_chunk, max_chars)

    @mcp.tool()
    def search_resources(
        query: str, goal_id: int | None = None, resource_ids: list[int] | None = None, limit: int = 10
    ) -> list[dict[str, Any]]:
        """Full-text search across ingested resources. Each hit names the resource, section, page or
        chapter ref, a snippet with [matches] marked, and the chunk to read on with read_resource.
        """
        with session_scope() as s:
            return services.search_resources(s, query, goal_id, resource_ids, limit)

    @mcp.tool()
    def link_resources_to_goal(goal_id: int, resource_ids: list[int]) -> dict[str, Any]:
        """Attach resources to a goal so they show on its roadmap and scope searches."""
        with session_scope() as s:
            before = undo_svc.links_before(s, resource_ids)
            n = services.link_resources(s, goal_id, resource_ids)
            services.record_action(
                s,
                "link_resources_to_goal",
                f"Linked {n} resource{'s' if n != 1 else ''} to goal {goal_id}",
                {"goal_id": goal_id, "resource_ids": resource_ids},
                undo=before,
            )
            return {"goal_id": goal_id, "linked": n}

    @mcp.tool()
    def upsert_note_sheet(topic_id: int, markdown: str) -> dict[str, Any]:
        """Write the learner's Markdown note sheet for a topic (replaces it). Committed to the notes git repo.

        Merge with the existing sheet (read_note_sheet) rather than dropping content. Use fenced code
        blocks with a language, ```mermaid blocks for flow and sequence diagrams, $...$ or $$...$$ for
        math, and raw <svg>...</svg> for drawn diagrams: each SVG is sanitized, saved as a file next to
        the sheet and replaced by an image link (diagrams_saved lists them).
        Leave out to-do lists: the dashboard shows the topic's open concepts and outcomes beside the
        sheet, from the roadmap. Put what to do next in the log reply, and mark items from logs.
        """
        with session_scope() as s:
            head = notes.head()
            result = notes_svc.write_note_sheet(s, notes, topic_id, markdown)
            title = services_title(s, topic_id)
            services.record_action(
                s,
                "upsert_note_sheet",
                f"Wrote notes for '{title}' ({result['words']:,} words)",
                {"topic_id": topic_id, "path": result["path"]},
                undo=undo_svc.notes_change(head, result["commit"], topic_id),
            )
            return result

    @mcp.tool()
    def save_note_asset(topic_id: int, name: str, svg: str) -> dict[str, Any]:
        """Save an SVG diagram for a topic's notes (sanitized: no scripts, external links or HTML).

        name: a short slug such as "bridge-network"; saving the same name again replaces it.
        Returns the Markdown image line to put in the sheet with upsert_note_sheet.
        """
        with session_scope() as s:
            head = notes.head()
            result = notes_svc.save_note_asset(s, notes, topic_id, name, svg)
            services.record_action(
                s,
                "save_note_asset",
                f"Saved diagram '{name}' for '{services_title(s, topic_id)}'",
                {"topic_id": topic_id, "path": result["path"]},
                undo=undo_svc.notes_change(head, result["commit"], topic_id),
            )
            return result

    @mcp.tool()
    def read_note_sheet(topic_id: int) -> str:
        """The current Markdown note sheet for a topic, or an empty string if there is none."""
        with session_scope() as s:
            return notes_svc.read_note(s, notes, topic_id)

    @mcp.tool()
    def list_note_sheets(goal_id: int) -> list[dict[str, Any]]:
        """The goal's note sheets in roadmap order, grouped by module, with word counts."""
        with session_scope() as s:
            return notes_svc.list_note_sheets(s, goal_id)

    @mcp.tool()
    def search_notes(query: str, goal_id: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
        """Full-text search over the learner's notes. Each hit names the topic and shows a snippet with «matches»."""
        with session_scope() as s:
            return notes_svc.search_notes(s, query, goal_id, limit)

    @mcp.tool()
    def get_note_history(topic_id: int) -> list[dict[str, Any]]:
        """Commits that changed a topic's sheet, newest first (from the notes git repo)."""
        with session_scope() as s:
            return notes_svc.note_detail(s, notes, topic_id)["history"]

    @mcp.tool()
    def export_notes(goal_id: int, format: str = "md", include_text: bool = False) -> dict[str, Any]:
        """Export a goal's notes. format: "md" (one Markdown file, diagrams embedded), "zip" (sheets and
        diagram files plus a combined notes.md) or "pdf" (the dashboard's print view; save as PDF there).

        Returns the dashboard link to download or open. include_text=true also returns the Markdown
        (md only, up to 200,000 characters).
        """
        if format not in ("md", "zip", "pdf"):
            raise services.DomainError('format must be "md", "zip" or "pdf".')
        with session_scope() as s:
            services.get_goal(s, goal_id)
            links = {
                "md": f"/api/goals/{goal_id}/notes/export.md",
                "zip": f"/api/goals/{goal_id}/notes/export.zip",
                "pdf": f"/notes/print?goal={goal_id}",
            }
            out: dict[str, Any] = {
                "format": format,
                "path": links[format],
                "note": "Open this path on the dashboard (e.g. http://localhost:8765" + links[format] + ").",
            }
            if include_text and format == "md":
                out["markdown"] = notes_svc.export_markdown(s, notes, goal_id)[:200_000]
            return out

    @mcp.tool()
    def list_focuses(goal_id: int | None = None, include_closed: bool = False) -> list[dict[str, Any]]:
        """The learner's focuses (short-term goals): proposed and active ones, closed ones when asked.
        Each has its topics in order with done/target level/round, progress and the next topic."""
        with session_scope() as s:
            return focus_svc.list_focuses(s, goal_id, include_closed)

    @mcp.tool()
    def create_focus(
        goal_id: int,
        picks: list[focus_svc.Pick],
        title: str = "",
        note: str = "",
        target_date: date | None = None,
        learner_asked: bool = False,
    ) -> dict[str, Any]:
        """Make a focus: a short-term goal over parts of an ACTIVE roadmap. picks are modules, sections
        or topics by id (from get_goal_tree); the focus holds every atomic topic under them, in roadmap
        order. Each item aims one level above the topic's current mastery, so a topic finished before
        comes back as a new round. Topics already waiting in another open focus are skipped.

        Set learner_asked=true only when the learner asked for this focus in this conversation;
        otherwise it waits as "proposed" until they start it on the dashboard.
        """
        with session_scope() as s:
            new = focus_svc.FocusNew(goal_id=goal_id, picks=picks, title=title, note=note, target_date=target_date)
            out = focus_svc.create_focus(s, new, actor="agent", learner_asked=learner_asked)
            f = out["focus"]
            verb = "Started" if f["status"] == "active" else "Proposed"
            services.record_action(
                s,
                "create_focus",
                f"{verb} focus '{f['title']}' ({f['total']} topics)",
                {"focus_id": f["id"]},
                undo={"kind": "focus_new", "focus_id": f["id"]},
            )
            return out

    @mcp.tool()
    def add_to_focus(focus_id: int, picks: list[focus_svc.Pick]) -> dict[str, Any]:
        """Add more modules, sections or topics to a focus (the learner asked for it)."""
        with session_scope() as s:
            undo = focus_svc.snapshot(s, focus_id)
            out = focus_svc.add_picks(s, focus_id, picks)
            services.record_action(
                s,
                "add_to_focus",
                f"Added {out['added']} topics to focus '{out['focus']['title']}'",
                {"focus_id": focus_id},
                undo=undo,
            )
            return out

    @mcp.tool()
    def complete_focus_item(item_id: int, note: str, level: int | None = None) -> dict[str, Any]:
        """Tick a focus topic off when the learner tells you they finished it. This records mastery at
        once (default: the item's target level; never lower than the topic has), so coverage moves.
        note: what showed it, in the learner's words (what they built, solved or explained).
        For a long free-text report of a study session, use submit_log instead: its matches finish
        focus items that reach their target too."""
        with session_scope() as s:
            item = s.get(focus_svc.FocusItem, item_id)
            before_event, before_done = (item.event_id, item.done_at) if item else (None, None)
            item, event = focus_svc.complete_item(s, item_id, level, note, actor="agent")
            services.record_action(
                s,
                "complete_focus_item",
                f"Finished '{services_title(s, item.topic_id)}' ({event.level.name.lower()})",
                {"item_id": item_id, "event_id": event.id},
                undo=focus_svc.tick_undo(item, event, before_event, before_done),
            )
            return focus_svc.focus_dict(s, focus_svc.get_focus(s, item.focus_id))

    @mcp.tool()
    def update_focus(focus_id: int, changes: focus_svc.FocusEdit, learner_confirmed: bool) -> dict[str, Any]:
        """Rename a focus, change its note or target date, or close it ('closed') or reopen it
        ('active'). Only after the learner said so (learner_confirmed=true)."""
        if not learner_confirmed:
            raise services.DomainError("Ask the learner first, then call again with learner_confirmed=true.")
        with session_scope() as s:
            undo = focus_svc.snapshot(s, focus_id)
            f = focus_svc.update_focus(s, focus_id, changes)
            services.record_action(s, "update_focus", f"Updated focus '{f.title}'", {"focus_id": focus_id}, undo=undo)
            return focus_svc.focus_dict(s, f)

    @mcp.tool()
    def get_action_log(limit: int = 20) -> list[dict[str, Any]]:
        """The most recent changes made through these tools, newest first, with which were undone."""
        with session_scope() as s:
            rows = s.exec(select(ActionLog).order_by(col(ActionLog.id).desc()).limit(min(limit, 200))).all()
            return [undo_svc.action_dict(r) for r in rows]

    @mcp.tool()
    def undo_last_action(confirm: bool = False) -> dict[str, Any]:
        """Undo the most recent change that has not been undone yet; call again to step further back.

        First call with confirm=false: it changes nothing and says what would be undone, or why it
        cannot be. Tell the learner, and only after they agree call again with confirm=true.
        Undoing a log's matches voids those mastery changes (kept as history) and recomputes coverage.
        An approved roadmap change cannot be undone: propose the reverse change instead.
        """
        with session_scope() as s:
            if not confirm:
                return undo_svc.preview(s) | {"next_step": "Ask the learner, then call with confirm=true."}
            result = undo_svc.undo_last(s, notes)
            services.record_action(
                s,
                undo_svc.UNDO_TOOL,
                f"Undid: {result['undone']['summary']}",
                {"action_id": result["undone"]["id"], "effect": result["effect"]},
            )
            return result

    @mcp.tool()
    def get_progress_report(goal_id: int, days: int = 30) -> dict[str, Any]:
        """Progress over time: daily coverage, hours logged and plan completion for the last `days` days;
        pace against the target date (status on_track | behind | past_due | done | no_target | no_data,
        projected finish, hours per week needed); streaks; this week's gain; mastery by module.

        Pace counts roadmap hours covered (estimates weighted by mastery), not time spent. Use this for
        "how am I doing?" and weekly reviews.
        """
        with session_scope() as s:
            return progress.progress_report(s, goal_id, days)

    @mcp.tool()
    def get_weekly_review(goal_id: int, week: date | None = None) -> dict[str, Any]:
        """A goal's weekly review (weeks run Monday to Sunday in the learner's time zone). week: any
        day of the week; default: last week while it has activity and no review, else this week.

        Computed from evidence: figures (coverage gained, hours logged, plan minutes), moved (topics
        whose level changed and concepts/outcomes marked, with their logs), stuck (topics at
        introduced 7+ days, skipped blocks with notes, logs not matched yet, focuses with nothing
        finished), decisions (open proposals, pace). Also the saved summary/next actions/reflection,
        and comparison with the previous saved review, or first_snapshot=true when there is none:
        then make no comparisons. Use the weekly_review prompt for the workflow."""
        with session_scope() as s:
            return review_svc.review_dict(s, goal_id, week)

    @mcp.tool()
    def save_weekly_review(
        goal_id: int,
        week: date,
        summary: str,
        next_actions: list[review_svc.NextAction],
        replace: bool = False,
    ) -> dict[str, Any]:
        """Save the written part of a weekly review: a 2-4 sentence summary built only from the
        review's moved and stuck sections (never claim progress they don't show), and 1-3 next
        actions, each optionally tied to an atomic topic (topic_id). The learner's reflection is
        theirs to write on the dashboard; it is kept. A week that already has a review needs
        replace=true, only after the learner agreed."""
        with session_scope() as s:
            body = review_svc.ReviewIn(summary=summary, next_actions=next_actions)
            undo = review_svc.before(s, goal_id, week)
            row, _warnings = review_svc.save(s, goal_id, week, body, actor="agent", replace=replace)
            services.record_action(
                s,
                "save_weekly_review",
                f"Saved the weekly review of {row.week_start.isoformat()}",
                {"goal_id": goal_id, "week_start": row.week_start.isoformat()},
                undo=undo,
            )
            return review_svc.review_dict(s, goal_id, row.week_start)

    @mcp.tool()
    def get_revision_queue(goal_id: int | None = None) -> dict[str, Any]:
        """Topics due or overdue for revision, then those due in the next 7 days, for every running goal
        (or one). Learned topics come back after 1, 3, 7, 21 and 60 days, then every 60: each row has
        its step, last revision, due date and days overdue. Due topics also appear in
        get_plan_candidates as "revise" candidates: plan a short revise block (15-30 min) with sources."""
        with session_scope() as s:
            return revision_svc.queue(s, goal_id)

    @mcp.tool()
    def record_revision(topic_id: int, recall: Recall, note: str) -> dict[str, Any]:
        """Record that the learner revised a topic, from their own words: recall is good (remembered
        it: the next gap is longer), hard (with effort: same gap again) or forgot (back to tomorrow).
        note quotes what they said. Revising never changes mastery; a log match at the topic's current
        level already counts as a good revision, so don't record it twice."""
        with session_scope() as s:
            body = revision_svc.RevisionIn(recall=recall, note=note)
            row, sched = revision_svc.record(s, topic_id, body, actor="agent")
            services.record_action(
                s,
                "record_revision",
                f"Revised '{services_title(s, topic_id)}' ({row.recall})",
                {"topic_id": topic_id, "revision_id": row.id},
                undo=revision_svc.undo_spec([row.id or 0]),
            )
            return {"revision_id": row.id, "schedule": sched}

    @mcp.tool()
    def create_quiz(topic_id: int, questions: list[quiz_svc.QuestionIn], title: str = "") -> dict[str, Any]:
        """Write a quiz on one atomic topic of an active goal, from its note sheet (note_detail):
        3-10 questions, each checking one of the topic's concepts or outcomes (copy it into concept
        or outcome). choice: 2-5 different choices, answer one of them word for word; short: a model
        answer of 1-3 sentences. Add a one-line explanation. Ask about what the notes explain, not
        trivia."""
        with session_scope() as s:
            body = quiz_svc.QuizIn(title=title, questions=questions)
            row, _ = quiz_svc.create(s, topic_id, body, actor="agent")
            services.record_action(
                s,
                "create_quiz",
                f"Wrote '{row.title}' ({len(row.questions)} questions)",
                {"quiz_id": row.id, "topic_id": topic_id},
                undo=quiz_svc.undo_new(row),
            )
            return quiz_svc.quiz_dict(s, row)

    @mcp.tool()
    def list_quizzes(goal_id: int | None = None, topic_id: int | None = None) -> list[dict[str, Any]]:
        """Quizzes of a topic, of a goal, or of every goal, with attempts, last and best score."""
        with session_scope() as s:
            return quiz_svc.list_quizzes(s, goal_id, topic_id)

    @mcp.tool()
    def get_quiz(quiz_id: int) -> dict[str, Any]:
        """A quiz with its answers, explanations and past attempts. To quiz the learner in chat, ask
        one question at a time and keep the answers to yourself until they have answered."""
        with session_scope() as s:
            return quiz_svc.quiz_dict(s, quiz_svc.get_quiz(s, quiz_id))

    @mcp.tool()
    def record_quiz_attempt(
        quiz_id: int,
        answers: list[quiz_svc.AnswerIn],
        learner_confirmed: bool,
        count_as_practice: bool = False,
    ) -> dict[str, Any]:
        """Record the learner's go at a quiz taken in chat. Choice answers are scored here; for a
        short answer, show the model answer and pass the grade the learner gave themselves (right,
        partly, wrong). Set learner_confirmed only after they agreed to record it. The result counts
        as a revision of a started topic and marks the items of right answers (at 50%+).
        count_as_practice raises an Introduced topic to Practiced at 80%+, only when the learner
        asked for it."""
        if not learner_confirmed:
            raise services.DomainError(
                "Ask the learner before recording their quiz result, then pass learner_confirmed."
            )
        with session_scope() as s:
            body = quiz_svc.AttemptIn(answers=answers, count_as_practice=count_as_practice)
            result, undo = quiz_svc.attempt(s, quiz_id, body, actor="agent")
            services.record_action(
                s,
                "record_quiz_attempt",
                f"Recorded '{quiz_svc.get_quiz(s, quiz_id).title}': {result['score_pct']}%",
                {"quiz_id": quiz_id, "attempt_id": result["attempt_id"]},
                undo=undo,
            )
            return result

    @mcp.tool()
    def get_timeline(goal_id: int) -> dict[str, Any]:
        """A goal's dates against its roadmap: the goal's target date and start, each module with its
        target date, coverage, roadmap hours left, hours a week needed and warnings (after the goal,
        out of roadmap order, overdue, behind), active focuses, and what needs a date. Use it before
        suggesting dates: base them on hours_left and the learner's hours_per_week."""
        with session_scope() as s:
            return dates_svc.timeline(s, goal_id)

    @mcp.tool()
    def set_target_dates(
        goal_id: int,
        learner_agreed: bool,
        goal: date | None = None,
        modules: list[dates_svc.ModuleDate] | None = None,
        focuses: list[dates_svc.FocusDate] | None = None,
        clear_goal_date: bool = False,
    ) -> dict[str, Any]:
        """Set target dates on a goal, its modules and its focuses in one call, after the learner
        agreed to them (learner_agreed). Dates are theirs: suggest, never invent a deadline. Only what
        you send changes; a module or focus date of null clears it, clear_goal_date clears the goal's.
        Nothing is refused: what doesn't fit comes back as warnings in the timeline. One undo puts
        every date back."""
        if not learner_agreed:
            raise services.DomainError("Suggest the dates first; set them only after the learner agreed.")
        with session_scope() as s:
            fields: dict[str, Any] = {"modules": modules or [], "focuses": focuses or []}
            if goal is not None or clear_goal_date:
                fields["goal"] = None if clear_goal_date else goal
            body = dates_svc.DatesIn(**fields)
            result, undo = dates_svc.set_dates(s, goal_id, body)
            services.record_action(
                s,
                "set_target_dates",
                f"Set {dates_svc.summary(undo)} on '{result['title']}'",
                {"goal_id": goal_id},
                undo=undo,
            )
            return result

    @mcp.tool()
    def get_replan_options(goal_id: int) -> dict[str, Any]:
        """Ways back for a goal that is behind its target date (status behind or past_due): move_date
        (the projected finish rounded up to a Sunday, and the hours a week that would keep the date)
        and cut_topics (not-started topics from the end of the roadmap until the rest fits; never a
        started topic, one in an open focus or a prerequisite), with coverage before and after, and a
        `sentence` to lead with. `offer` is false while a re-plan proposal waits or the learner
        rejected one in the last 7 days: then don't bring it up. To offer it, show both options and
        propose the one the learner picks: propose_goal_change kind "replan" with a set_target_date
        op and/or remove_topic ops."""
        with session_scope() as s:
            return replan_svc.options(s, goal_id)

    @mcp.tool()
    def add_learning_note(text: str, learner_agreed: bool) -> dict[str, Any]:
        """Add one dated line to the learner's How I learn page, under "Noticed by your agent", after
        they agreed to it (learner_agreed), e.g. "Short evening blocks work better than one long one".
        It never changes what they wrote. Read the page first in get_overview's profile.how_i_learn."""
        if not learner_agreed:
            raise services.DomainError("Tell the learner what you noticed first; add it only after they agreed.")
        with session_scope() as s:
            profile = services.get_profile(s)
            before = {"kind": "profile", "before": {"how_i_learn": profile.how_i_learn}}
            profile = services.add_learning_note(s, text)
            services.record_action(s, "add_learning_note", "Added a note to How I learn", {"text": text}, undo=before)
            return {"how_i_learn": profile.how_i_learn}

    def skill_file(name: str) -> str:
        path = settings.skill_dir / name
        return path.read_text() if path.is_file() else "The learning-tracker skill is not installed on this server."

    @mcp.resource(
        "skill://learning-tracker/SKILL.md",
        name="learning-tracker-skill",
        title="Learning Tracker skill",
        description="How to coach the learner with these tools: workflows, roadmap quality, rules.",
        mime_type="text/markdown",
    )
    def skill_main() -> str:
        return skill_file("SKILL.md")

    @mcp.resource(
        "skill://learning-tracker/references/{name}",
        name="learning-tracker-skill-reference",
        title="Learning Tracker skill reference",
        description="roadmap-quality.md, workflows.md or tools.md.",
        mime_type="text/markdown",
    )
    def skill_reference(name: str) -> str:
        if name not in ("roadmap-quality.md", "workflows.md", "tools.md"):
            raise services.DomainError("Unknown reference: use roadmap-quality.md, workflows.md or tools.md.")
        return skill_file(f"references/{name}")

    for prompt in PROMPTS:
        mcp.prompt(name=prompt.name, title=prompt.title, description=prompt.description)(prompt.render)

    return mcp
