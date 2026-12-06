# Project plan

The full plan with diagrams is a Claude doc: <https://claude.ai/artifact/D4LeNtRSP2YojGiMVyS9yD>.
This file is the in-repo summary.

## Principle

The agent is the only writer; the dashboard is a live, read-mostly view. Every change goes
through the Learning MCP server, inside one FastAPI app backed by SQLite and a git-versioned
notes folder. The app makes no LLM calls: reasoning runs in the learner's MCP client.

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
| Design | DESIGN.md adapted from awesome-design-md (Linear); impeccable skill for UI work |

Open: phone access while local (recommended: wait for the VPS move).

## Phases

| Phase | Scope | Gate to next |
| --- | --- | --- |
| 0. Foundations (done) | FastAPI + SQLite schema and migrations, MCP server with goal/notes/profile tools and playbook prompts, notes git repo, coverage math + tests, Docker image + compose, dashboard shell with live Roadmap and Changes screens | Tools pass contract tests |
| 1. MVP loop | Resource ingestion (web, PDF, EPUB, YouTube), daily plans, log matching with confidence, mastery updates, propose-approve suggestions, Today/Progress/Logs/Notes screens, Markdown/PDF export, undo | Two weeks of real daily use |
| 2. Insight | Weekly review and pace, spaced revision queue, quizzes from notes, agent eval suite | Learner approves Phase 3 scope |
| 3. Integrations | Calendar sync, reminders, multiple concurrent goals, GitHub / LeetCode signals | |

## Phase 1 milestones

One branch and pull request per milestone; the learner merges each.

| Milestone | Scope | Status |
| --- | --- | --- |
| M1 Logs and coverage | `submit_log`, `record_log_matches` with server-side rules, `list_logs`, `get_log`, timezone preference, daily coverage snapshots, Logs screen, today's gain on Roadmap | Done |
| M2 Daily plans | `get_plan_candidates`, `create_daily_plan`, `get_plan`, `update_plan_block`, Today screen with tickable blocks | In review |
| M3 Propose-approve | Proposals with coverage impact, approve/reject in chat and on the Changes screen, goal history | Next |
| M4 Ingestion | Web, PDF, EPUB, YouTube, pasted text, `data/inbox` drop folder, resource search | |
| M5 Notes and export | Notes screen, SVG assets, note search, Markdown/zip export, print-ready PDF view | |
| M6 Progress, undo, polish | Progress screen, `undo_last_action`, impeccable audit and polish | |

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
