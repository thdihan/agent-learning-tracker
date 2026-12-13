# Project plan

The full plan with diagrams is a Claude doc: <https://claude.ai/artifact/D4LeNtRSP2YojGiMVyS9yD>.
This file is the in-repo summary.

## Principle

The agent is the only writer; the dashboard is a live, read-mostly view. Every change goes
through the Learning MCP server, inside one FastAPI app backed by SQLite and a git-versioned
notes folder. Reasoning runs in the learner's MCP client; the one exception is the optional
**Plan with AI**, which calls an OpenAI-compatible API the learner configures.

## Decisions

| Topic | Decision |
| --- | --- |
| Agent interface | MCP clients only: Claude Desktop, Claude Code, Antigravity and others |
| Hosting | Local Docker Compose now; same image and `./data` folder move to a VPS later |
| Backend | Python FastAPI |
| Database | SQLite (WAL); the agent matches logs to topics itself, so no embeddings |
| Coverage credits | 30% / 65% / 100% for Introduced / Practiced / Applied, weighted by topic hours |
| Notes | Markdown in a local git repo, auto-committed, indexed in SQLite |
| Goal changes | Propose-approve: the agent proposes, the learner approves every change |
| Design | DESIGN.md "Transit line" world (modules as lines, topics as stations; light and dark follow the system); impeccable skill for UI work |

Open: phone access while local (recommended: wait for the VPS move).

## Phases

| Phase | Scope | Gate to next |
| --- | --- | --- |
| 0. Foundations (done) | FastAPI + SQLite schema and migrations, MCP server with goal/notes/profile tools and playbook prompts, notes git repo, coverage math + tests, Docker image + compose, dashboard shell with live Roadmap and Changes screens | Tools pass contract tests |
| 1. MVP loop | Resource ingestion (web, PDF, EPUB, YouTube), daily plans, log matching with confidence, mastery updates, propose-approve suggestions, Today/Progress/Logs/Notes screens, Markdown/PDF export, undo | Two weeks of real daily use |
| 2. Habit loop | Weekly review, spaced revision, quizzes from notes, dates and calendar, reminders, re-plan on slip, capture (lectures, note types, cited briefs), courses with deadlines; agent eval suite (milestones M10 to M17 below) | Learner approves Phase 3 scope |
| 3. Reach | Share a roadmap, study group or mentor, phone (PWA), GitHub / LeetCode signals, Notion import and export (multiple concurrent goals: done) | |

## Phase 1 milestones

One branch and pull request per milestone; the learner merges each.

| Milestone | Scope | Status |
| --- | --- | --- |
| M1 Logs and coverage | `submit_log`, `record_log_matches` with server-side rules, `list_logs`, `get_log`, timezone preference, daily coverage snapshots, Logs screen, today's gain on Roadmap | Done |
| M2 Daily plans | `get_plan_candidates`, `create_daily_plan`, `get_plan`, `update_plan_block`, Today screen with tickable blocks | Done |
| M3 Propose-approve | `propose_goal_change` with coverage impact, `list_proposals`, `resolve_proposal`, `get_goal_history`, approve/reject on the Changes screen, `review_goal` playbook | Done |
| M4 Ingestion | `ingest_resource` (web, PDF, EPUB, YouTube, inbox files), `add_text_resource`, outlines, `read_resource`, FTS5 `search_resources`, topic sources, Sources on Roadmap | Done |
| M5 Notes and export | SVG sanitizer and diagram assets, `save_note_asset`, `list_note_sheets`, FTS5 `search_notes`, `get_note_history`, `export_notes`; Notes screen (reading view, Mermaid, KaTeX, highlighted code, search, versions), Markdown/zip downloads, print view for PDF | Done |
| M6 Progress, undo, polish | `get_progress_report` (series, pace vs target date, streaks, modules) and the Progress screen; `undo_last_action` with preview and step-back, voided mastery events, git revert for notes; impeccable audit fixes (phone tab bar, skip link, page titles, targeted reduced motion, chart tokens) | Done |
| M7 Depth, deletion, agent skill | Topics carry description, concepts, outcomes and approach, enforced before activation and in proposals; `delete_goal` (tool and dashboard); one-call tools (`get_overview`, `draft_roadmap`, `ingest_resources`, `submit_log` with matches); the `skills/learning-tracker` agent skill, also served as MCP resources and a zip; `learning-tracker demo` | Done |
| M8 Readable text, detailed days | Markdown rendered with a standard parser (react-markdown, GFM, no raw HTML); double-escaped `\n` repaired on write and read (`clean_text`); plan blocks carry `steps` and `sources`, required by the server; `edit_topic` proposals can suggest sources; the skill researches each day's slice and covers suggesting topics and sources | Done |
| M9 Model API (no agent) | `llm.py` OpenAI-compatible client (FreeLLMAPI and others) configured by `LT_LLM_*`; **Plan with AI** on Today runs the `plan_day` workflow with the skill's instructions and the same server rules, retrying with the server's refusal | Done |

### Log matching rules (enforced by the server)

- Matches name leaf topics of the log's goal, one match per topic.
- A match below 0.7 confidence counts only with `learner_confirmed=true`.
- A log raises a topic one level at most; only `project` evidence may jump straight to Applied.
- Logs never lower a level; such matches are skipped and reported.
- If any match breaks a rule, nothing is applied and the error lists every problem.
- Mastery events carry the log's day, so a backdated log counts on its own day and later
  snapshots are recomputed.

### Daily plan rules (enforced by the server)

- Plans only for active goals; one plan per goal and day; replacing needs `replace=true`
  after the learner agrees.
- Plans for today or up to 7 days ahead.
- Block minutes add up to the target hours within 10%; block topics belong to the goal.
- Candidates rank gaps (unstarted topics before work already started, or prerequisites of
  started topics), then topics stuck at Introduced for 7+ days, then the next unstarted
  topics, then topics to deepen.
- Ticking a block never changes mastery; only logs do. Ticking is the one write the
  dashboard makes (`POST /api/plan-blocks/{id}`), because it is the learner's own action.

### Proposal rules (enforced by the server)

- Proposals are for active goals only; drafts change through `set_goal_structure`.
- Changes: `add_module`, `add_topic` (optionally a subtopic, or after a sibling),
  `edit_topic` (title, description, estimate), `remove_topic` (soft; history kept). Topics
  nest one level deep.
- Every change is checked against the current roadmap when proposed and again on approval;
  a proposal that no longer fits is refused and should be rejected.
- Coverage impact is simulated in memory; nothing changes until the learner approves.
- At most 3 open proposals per goal; no duplicate open titles; a rejected title is refused
  unless `learner_requested=true`.
- `resolve_proposal` requires `learner_confirmed=true`; the dashboard's Approve/Reject buttons
  are the learner's own action. Approval bumps the goal version and stores the diff.

### Ingestion

- Extractors (permissive licences only): trafilatura (Apache-2.0) for web pages, pypdf
  (BSD) for PDFs, EPUB parsed as a zip with lxml (BSD), youtube-transcript-api (MIT).
- Sections are stored as chunks of at most 2,000 characters with a SQLite FTS5 index
  (porter stemming, bm25 ranking, all words first then any word).
- Re-ingesting a source replaces its text and keeps its id, so topic sources stay valid.
- Downloads are capped at `LT_MAX_RESOURCE_MB`, every redirect hop is checked, and private
  or local addresses are refused unless `LT_ALLOW_PRIVATE_URLS=true`. When an HTTP(S) proxy is
  configured, it resolves host names; literal private IPs and local names are still refused.
- Inbox files are addressed as `inbox:<name>` and must resolve inside `data/inbox`.

## Phase 2 milestones

Taken from the Notion competitor report (<https://claude.ai/artifact/M8UsCANQCWf4CFCFLyeXX7>):
Notion builds the habit loop around learning (reviews, reminders, dates, quizzes); this app keeps
the learning model Notion cannot compute (mastery, coverage, evidence) and adds the loop.

Each milestone is a GitHub milestone with one tracking issue holding its to-do list, and goes
through the same steps:

1. **Plan**: a short design (data, MCP tools, by-hand route and control, screens, rules) posted
   on the tracking issue.
2. **Review**: the learner approves or changes the plan. Nothing is built before this.
3. **Development** on one branch.
4. **Pull request** against `main` with green CI.
5. **Manual test**: the learner runs the PR's test steps and merges.
6. **Next milestone** starts at step 1.

Every milestone follows the architecture rules in `CLAUDE.md`: thin MCP tools over `services`,
`record_action` with `undo=`, a by-hand route and control for every agent write, the agent skill,
`mcp_server.INSTRUCTIONS` and `prompts.py` kept in step, and both themes checked.

| Milestone | Scope | Inspired by | Status |
| --- | --- | --- | --- |
| M10 Weekly review | A review per goal and week: *Moved* (topics that changed level, with their logs), *Stuck* (topics at Introduced 7+ days, skipped blocks), *Next* (2 or 3 actions), *Decisions* (open proposals). Evidence rules: only dated mastery events count as progress, the first review is labeled a first snapshot, no trends without a previous review. "This week" on Progress, MCP tools, skill section | Notion weekly digest, planner check-in | Done |
| M11 Spaced revision | Revision due dates per topic from mastery and revision events (1, 3, 7, 21, 60 days; good steps on, hard repeats, forgot resets); same-level log matches count as revisions; ticking a revise block asks for recall; due topics ranked into plan candidates as revise blocks; "Due for revision" on Now; mark revised by hand | Notion spaced-repetition templates | Done |
| M12 Quizzes from notes | Quizzes per atomic topic, 3-10 questions (multiple choice or short answer) each tied to a concept or outcome; written by an agent from the note (`create_quiz`), by hand, or with Generate with AI; taken on Notes (short answers self-graded against the model answer); a result counts as a revision (80%+ good, 50-79% hard, below forgot), ticks the items answered right at 50%+, and, if the learner asks, raises Introduced to Practiced at 80%+ as `quiz` log evidence; "Take quiz" on due revisions; quizzes in the weekly review | Notion interactive quiz blocks | Done |
| M13 Dates and calendar | Optional target dates on modules (goals and focuses had them); warnings, never refusals, when dates don't fit (after the goal, out of roadmap order, overdue, behind the learner's weekly hours); a Timeline on Roadmap with a "needs a date" list and date fields; `get_timeline` and `set_target_dates` (after the learner agreed, one undo); `dates` in `get_overview`; `due:` plan candidates for modules due within two weeks; a private read-only `.ics` link per account (day plans, target dates, revisions due) from Settings | Notion calendar and timeline views, organize-my-semester | In review |
| M14 Reminders and check-ins | Notification settings; email nudges through `mailer.py` (session not planned, revision due, weekly review ready); a server scheduler; optional Plan with AI each morning | Notion custom agents on a schedule, reminders | Planned |
| M15 Re-plan and learner profile | When pace is behind the target date, a proposal offers "move the date" or "cut these topics" with coverage impact; a free-text "How I learn" page served by `get_overview` and to Plan with AI | Notion planner "we slipped", Notion memory | Planned |
| M16 Capture | Upload a lecture recording or transcript: summary into the topic's note and a drafted log to confirm; note types (open questions, FAQ, module retrospective); "explain X from my resources" as a cited brief saved as a note | Notion Notetaker, knowledge-capture, research-documentation | Planned |
| M17 Courses with deadlines | Syllabus import into a roadmap with dated assessments (exams, assignments), date conflicts kept visible; Upcoming and Undated lists; a board view of a focus by mastery level | organize-my-semester, spec-to-implementation | Planned |

Phase 3 backlog (not yet milestones): public read-only progress page and roadmap templates; a
viewer role and comments for a study group or mentor; an installable PWA with a share target;
GitHub and LeetCode activity as suggested logs; Notion import and export.
