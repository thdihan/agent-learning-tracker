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
| Database | SQLite (WAL); FTS5 and sqlite-vec added with log matching |
| Coverage credits | 30% / 65% / 100% for Introduced / Practiced / Applied, weighted by topic hours |
| Notes | Markdown in a local git repo, auto-committed, indexed in SQLite |
| Goal changes | Propose-approve: the agent proposes, the learner approves every change |
| Design | DESIGN.md adapted from awesome-design-md (Linear); impeccable skill for UI work |

Open: embedding model (recommended: local fastembed); phone access while local (recommended: wait for the VPS move).

## Phases

| Phase | Scope | Gate to next |
| --- | --- | --- |
| 0. Foundations (done) | FastAPI + SQLite schema and migrations, MCP server with goal/notes/profile tools and playbook prompts, notes git repo, coverage math + tests, Docker image + compose, dashboard shell with live Roadmap and Changes screens | Tools pass contract tests |
| 1. MVP loop | Resource ingestion (web, PDF, EPUB, YouTube), daily plans, log matching with confidence, mastery updates, propose-approve suggestions, Today/Progress/Logs/Notes screens, Markdown/PDF export, undo | Two weeks of real daily use |
| 2. Insight | Weekly review and pace, spaced revision queue, quizzes from notes, agent eval suite | Learner approves Phase 3 scope |
| 3. Integrations | Calendar sync, reminders, multiple concurrent goals, GitHub / LeetCode signals | |
