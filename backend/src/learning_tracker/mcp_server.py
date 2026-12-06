"""The Learning MCP server: the only way an agent changes the tracker.

Tools stay thin: rules live in services.py, and every write calls services.record_action
so the dashboard refreshes.
"""

from datetime import date
from typing import Any

import anyio
from mcp.server.mcpserver import MCPServer
from sqlmodel import col, select

from . import notes as notes_svc
from . import progress, services
from . import undo as undo_svc
from .config import get_settings
from .db import session_scope
from .models import ActionLog, BlockStatus, PlanMode, SuggestionStatus, SuggestionType
from .notes_repo import NotesRepo
from .prompts import PROMPTS


def services_title(s: Any, topic_id: int) -> str:
    from .models import Topic

    topic = s.get(Topic, topic_id)
    return topic.title if topic else f"topic {topic_id}"


INSTRUCTIONS = """\
You drive a personal learning tracker. The learner talks to you; a live dashboard shows
everything you change. Rules:
- Start a session with get_learner_profile and list_goals so you know the context.
- Never invent progress. Mastery changes only from the learner's own logs: submit_log stores
  the log, then record_log_matches applies the topics it shows. Ask the learner before
  counting any match below 0.7 confidence.
- Read resources through the tracker: ingest_resource (links, PDFs, EPUBs, YouTube, inbox files)
  or add_text_resource (pasted text), then read_resource and search_resources. Cite them in
  topics with sources so the learner knows where to study.
- Plan a day with get_plan_candidates, then create_daily_plan. Ask only for what is missing
  (hours, time window, mode, level), offering saved preferences as defaults.
- A goal starts as a draft: build its modules and topics with set_goal_structure, show the
  learner the roadmap, and call activate_goal only after they approve it.
- Active goals change only through proposals the learner approves: propose_goal_change shows
  the coverage impact; call resolve_proposal only with the learner's explicit decision. Keep
  proposals few and specific (at most 3 wait at once), and do not re-propose what they rejected.
- Keep topic estimates honest: est_hours is the time to reach "applied" level.
- To take something back, use undo_last_action: preview first, undo only after the learner agrees.
- For "how am I doing?", use get_progress_report and speak to pace against the target date.
"""


def build_server() -> MCPServer:
    mcp = MCPServer(name="learning-tracker", title="Learning Tracker", instructions=INSTRUCTIONS, version="0.1.0")
    settings = get_settings()
    notes = NotesRepo(settings.notes_dir)

    @mcp.tool()
    def get_learner_profile() -> dict[str, Any]:
        """The learner's preferences: default daily hours, time window, preferred modes, level, notes."""
        with session_scope() as s:
            return services.get_profile(s).model_dump(mode="json")

    @mcp.tool()
    def update_preferences(changes: services.ProfileIn) -> dict[str, Any]:
        """Update the learner's saved preferences. Only the fields you pass change."""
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
        """Replace a DRAFT goal's roadmap: ordered modules, each with ordered topics and optional subtopics.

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
    def get_goal_tree(goal_id: int) -> dict[str, Any]:
        """A goal's modules and topics with mastery level (0-3), coverage per module and overall."""
        with session_scope() as s:
            return services.goal_tree(s, goal_id)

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

        Block minutes must add up to hours * 60 within 10%. One plan per goal and day: if one exists,
        ask the learner, then pass replace=true. day defaults to the learner's today (up to 7 days ahead).
        summary is one or two sentences on the focus of the day.
        """
        with session_scope() as s:
            before = undo_svc.plan_before(s, goal_id, day)
            plan = services.create_daily_plan(s, goal_id, hours, blocks, mode, window, level, summary, day, replace)
            result = services.plan_dict(s, plan)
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
    def submit_log(goal_id: int, raw_text: str, hours: float | None = None, day: date | None = None) -> dict[str, Any]:
        """Store the learner's learning log verbatim (their words, not your summary) for an active goal.

        day defaults to the learner's today. Returns the goal's leaf topics with their current mastery:
        match the log against them and call record_log_matches.
        """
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

        kind: new (topics beyond the goal), deepen (go deeper, usually subtopics), gap (a missing
        prerequisite), adjust (estimates, renames, removals). changes is a list of operations:
        add_module, add_topic (optionally as a subtopic or after a sibling), edit_topic (title,
        description, est_hours) and remove_topic (soft: history is kept). reason: one or two sentences
        tied to the learner's own logs or goals. source: what prompted it, e.g. "log 12".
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

    @mcp.tool()
    async def ingest_resource(source: str, goal_id: int | None = None, title: str = "") -> dict[str, Any]:
        """Read a resource into the tracker so you can outline, read and search it.

        source: an http(s) link (article, docs page, PDF, EPUB, text, or a YouTube video's transcript)
        or "inbox:<file name>" from list_inbox. Ingesting the same source again refreshes it.
        Returns the resource with its outline (sections with index, title, level and page or chapter
        ref). Read sections with read_resource; cite them in topics as sources.
        """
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

    for prompt in PROMPTS:
        mcp.prompt(name=prompt.name, title=prompt.title, description=prompt.description)(prompt.render)

    return mcp
