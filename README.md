# Learning Tracker

An agent-driven learning tracker. You talk to an AI agent in the client you already use
(Claude Code, Claude Desktop, Antigravity or any MCP client); the agent changes your goals,
roadmap, progress and notes through this app's **Learning MCP server**; a live dashboard shows
the result. The app itself never calls an LLM.

- **Backend:** Python 3.12, FastAPI, SQLite, MCP Python SDK
- **Dashboard:** React + Vite + TypeScript + Tailwind CSS, served by the backend
- **Notes:** Markdown files in a git repo inside `data/notes`
- **Packaging:** one Docker image; all state lives in `./data`

> **Status: Phase 1 features are built.** Resource ingestion, goals, roadmaps, daily plans, daily logs,
> coverage, propose-approve goal changes, notes with diagrams, Markdown/PDF export, the
> Progress screen and undo all work. Next: two weeks of real daily use, then Phase 2 (weekly
> reviews, revision queue). See
> [docs/plan.md](docs/plan.md).

---

> **New here?** Follow the [first-day guided tour](docs/user-guide.md): install, connect your
> agent, approve a roadmap, plan, log, take notes and check progress, step by step with
> screenshots.

## Quick start (Docker, recommended)

**You need:** [Git](https://git-scm.com/downloads) and
[Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine with the
Compose plugin) running.

1. Clone the repository:

   ```bash
   git clone https://github.com/<you>/agent-learning-tracker.git
   ```

   ```bash
   cd agent-learning-tracker
   ```

2. Create your settings file:

   ```bash
   cp .env.example .env
   ```

   On Linux, set `PUID` and `PGID` in `.env` to the output of `id -u` and `id -g`, so the
   files in `./data` belong to you. On macOS and Windows the defaults are fine.

3. Build and start:

   ```bash
   docker compose up -d --build
   ```

4. Open the dashboard at **http://localhost:8765**. Check the API with
   `curl http://localhost:8765/api/health`.

5. Connect your agent (next section).

Stop it with `docker compose down`. Your data stays in `./data`.

### Try it with demo data

Want to see a filled-in tracker before connecting an agent? Add the demo goals:

```bash
docker exec -u 1000:1000 learning-tracker learning-tracker demo
```

(Use your `PUID:PGID` if you changed them. Without Docker: `cd backend && uv run learning-tracker demo`.)

You get **Demo: AI engineer foundations**: an active roadmap of 3 modules and 17 detailed
topics, three weeks of logs, today's plan, a note sheet with a diagram and a proposal waiting
on Changes. You also get **Demo: Kubernetes basics**, a draft to try approving, changing or
deleting. Run it again with `--reset` to start the demo over. When you're done, delete both
from the bottom of the Roadmap screen. Your own goals are never touched.

### Update to the latest version

```bash
git pull
```

```bash
docker compose up -d --build
```

Database migrations run automatically on start.

---

## Connect your agent

The MCP endpoint is **`http://localhost:8765/mcp`** (Streamable HTTP). If you set
`LT_API_TOKEN`, send it as `Authorization: Bearer <token>`.

### Claude Code

```bash
claude mcp add --transport http --scope user learning-tracker http://localhost:8765/mcp
```

With a token, add `--header "Authorization: Bearer <token>"`. Check with `claude mcp list`,
then ask Claude: *"Show me my learning goals."*

### Claude Desktop

Claude Desktop launches local MCP servers as commands. Add this to
`claude_desktop_config.json` (Settings → Developer → Edit Config) and restart Claude Desktop.
It runs the MCP server inside the already-running container over stdio, so no extra software
is needed:

```json
{
  "mcpServers": {
    "learning-tracker": {
      "command": "docker",
      "args": ["exec", "-i", "-u", "1000:1000", "learning-tracker", "learning-tracker", "mcp-stdio"]
    }
  }
}
```

Replace `1000:1000` with your `PUID:PGID` if you changed them.

### Antigravity

Add the server to Antigravity's `mcp_config.json` (the CLI reads
`~/.gemini/config/mcp_config.json`; a project can use `.agents/mcp_config.json`):

```json
{
  "mcpServers": {
    "learning-tracker": {
      "serverUrl": "http://localhost:8765/mcp"
    }
  }
}
```

With a token, add `"headers": { "Authorization": "Bearer <token>" }`. Check
[Antigravity's MCP docs](https://antigravity.google/docs/mcp) if your version uses a different
file location.

### Any other MCP client

Use the HTTP URL above, or launch `learning-tracker mcp-stdio` (local install) /
`docker exec -i -u 1000:1000 learning-tracker learning-tracker mcp-stdio` (Docker) as a stdio
server.

### Install the agent skill (recommended)

The repository ships an agent skill, [`skills/learning-tracker`](skills/learning-tracker/SKILL.md).
It teaches any agent how to coach you with this tracker: which tools to call for each job
(usually one or two), how to build a detailed roadmap from your resources, and the rules
(never invent progress, ask before approving or deleting).

- **Claude Code:** copy it into your personal skills folder:

  ```bash
  cp -r skills/learning-tracker ~/.claude/skills/
  ```

- **Claude Desktop or claude.ai:** download the zip from
  **http://localhost:8765/api/skill.zip** and add it in the app's skills settings.
- **Other agents that support skills** (`SKILL.md` folders): copy the folder to wherever
  they load skills from.
- **Agents without skill support** still get the essentials. The server sends condensed
  instructions when the agent connects, and serves the full skill as MCP resources
  (`skill://learning-tracker/SKILL.md` and `skill://learning-tracker/references/…`).

### What the agent gets

| Kind | Names |
| --- | --- |
| One-call tools | `get_overview` (all context), `draft_roadmap` (goal + resources + roadmap), `ingest_resources` (many sources, or every inbox file), `submit_log` with `matches` (log and match together) |
| Tools | `delete_goal`, `list_inbox`, `ingest_resource`, `add_text_resource`, `list_resources`, `get_resource_outline`, `read_resource`, `search_resources`, `link_resources_to_goal`, `get_learner_profile`, `update_preferences`, `list_goals`, `create_goal`, `set_goal_structure`, `activate_goal`, `get_goal_tree`, `get_progress_snapshot`, `get_plan_candidates`, `create_daily_plan`, `get_plan`, `update_plan_block`, `submit_log`, `record_log_matches`, `list_logs`, `get_log`, `propose_goal_change`, `list_proposals`, `resolve_proposal`, `get_goal_history`, `upsert_note_sheet`, `save_note_asset`, `read_note_sheet`, `list_note_sheets`, `search_notes`, `get_note_history`, `export_notes`, `get_progress_report`, `get_action_log`, `undo_last_action` |
| Prompts (playbooks) | `build_roadmap`, `plan_day`, `log_day`, `review_goal`, `organize_notes` |
| Resources | `skill://learning-tracker/SKILL.md`, `skill://learning-tracker/references/{roadmap-quality,workflows,tools}.md` |

A good first message: *"Use the build_roadmap prompt with these resources: …"*. The agent
creates a draft goal, shows you the roadmap, and activates it only after you approve.

### What a roadmap contains

A roadmap says what to learn, not just where to read about it. Every topic carries a short
description, the **concepts to understand**, what **you'll be able to do** when done, and
**how to proceed** (the order, which section to read, the exercises). Open any topic on the
Roadmap screen to see them. Broad subjects (say "Python for engineers", 20+ hours) are split
into subtopics of 2–12 hours, and every module ends with a milestone you build. The server
enforces this: a draft that only points at pages lists what's missing on the Roadmap screen,
and the agent can't activate it until the detail is there. Roadmaps made before this rule
can be deepened: ask *"Review my goal and deepen the thin topics."*

### Deleting a goal

Ask the agent (*"Delete my Docker goal"*) or use **Delete this goal** at the bottom of the
Roadmap screen and type the goal's title to confirm. This removes the roadmap, its plans,
logs and the progress they recorded, proposals and note sheets. Resources stay in your
library, and notes stay in the notes folder's git history. It can't be undone.

### Giving the agent resources

The tracker reads resources itself, so every agent client gets the same text, outlines and
search, and each roadmap topic can point at the exact chapter or pages to study.

| Resource | How |
| --- | --- |
| Web page, docs page, blog post | Paste the link |
| PDF or EPUB online | Paste the link |
| YouTube video | Paste the link (uses the video's transcript) |
| PDF, EPUB, Markdown, text or HTML file | Drop it in `data/inbox/`, then say *"Ingest the files in my inbox"* |
| Syllabus or notes | Paste the text into the chat |

PDFs are split by their bookmarks (or every 10 pages), EPUBs by chapter, web pages and
Markdown by heading, videos into 5-minute parts. Scanned PDFs without a text layer cannot be
read yet. Links that point to your own network (localhost, 192.168.x.x and so on) are
refused unless you set `LT_ALLOW_PRIVATE_URLS=true`. Roadmap shows each topic's sources and
the list of resources behind the goal.

### Progress and undo

- **Progress screen:** coverage over time, hours logged per day, and a breakdown of each
  module by mastery level. A sentence at the top says whether you are on track for the
  goal's target date and when you would finish at your recent pace. Pace is measured in
  *roadmap hours*: topic estimates weighted by mastery, so it counts progress, not time
  spent. Every chart has a table view. Ask the agent *"How am I doing against my target
  date?"* for the same report (`get_progress_report`).
- **Undo:** say *"Undo the last change"*. The agent first shows what it would undo, then undoes
  it once you agree; ask again to step further back. Undone steps stay on the Changes screen,
  marked *Undone*. Undoing a log's matches voids those mastery changes (they stay in the
  database as history) and recomputes coverage. Notes are restored from their git history.
  An approved roadmap change cannot be undone; the agent proposes the reverse change
  instead.

### Notes

Paste raw notes into the chat and say *"Organise these into my sheet for <topic>"* (the
`organize_notes` prompt does it carefully). The agent writes one Markdown sheet per topic,
with examples, tables, maths (`$...$`) and diagrams, and each save is a git commit.

- **Diagrams:** a ` ```mermaid ` block, or an SVG the agent draws. SVGs are cleaned on save
  (no scripts, event handlers, external links or embedded HTML) and stored as files next to
  the sheet, under `assets/`.
- **Notes screen:** sheets by module, a reading view, full-text search and each sheet's
  version history. The note icon on Roadmap opens a topic's sheet.
- **Export:** on the Notes screen, *PDF* opens a print view (choose *Save as PDF*),
  *Markdown* downloads one file with diagrams embedded, *Zip* downloads the sheets and
  diagram files. Agents can ask for the same links with `export_notes`.

Tell the agent your time zone once (*"My time zone is Asia/Dhaka"*) so "today" matches
your day.

### Planning a day

Ask the agent, or use the `plan_day` prompt:

> *Plan my day: 2 hours this evening, practice mode.*

The agent asks only for what is missing (hours, time window, mode, level), using your saved
preferences as defaults. It picks topics in this order: topics you skipped earlier in the
roadmap, topics stuck at Introduced for a week or more, the next unstarted topics, then
topics to deepen. Before writing blocks it reads the topic's sources and works out today's
slice, so a plan goes deeper than the roadmap: each block has 2–6 concrete steps, the exact
sources to use (pages, timestamps, links) and a "done when" deliverable. The **Today** screen
shows the plan as time-boxed blocks with their steps and sources. Tick or skip blocks there
or tell the agent; ticking does not change coverage, only your log does. Block minutes must
add up to your hours (within 10%), blocks of 15 minutes or more need steps, learn and revise
blocks need sources, and there is one plan per day: the agent asks before replacing it.

Roadmap text (topic approaches, module guides, plan steps) is Markdown, rendered with a
standard parser. Text an agent double-escaped (a literal `\n`) is repaired when saved and
when read.

### Planning a day without an agent (model API)

The Today screen can also plan the day itself through any OpenAI-compatible API, such as
[FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi), OpenRouter, Ollama or LM Studio.
This needs no agent, and with a free API it costs no paid tokens. Set it up in `.env`:

```bash
LT_LLM_BASE_URL=http://127.0.0.1:31415/v1   # your API; a bare host gets /v1 added
LT_LLM_API_KEY=freellmapi-...               # sent as "Authorization: Bearer <key>"
LT_LLM_MODEL=auto                           # FreeLLMAPI routes "auto"; or a model id
```

Restart the app. **Today** then shows **Plan with AI** when there is no plan, or **Replan
with AI** next to an existing one. Choose the hours, an optional time window, the mode and
anything to focus on. The app then does what the `plan_day` workflow asks of an agent:

1. It ranks the candidate topics (`get_plan_candidates`) and reads the cited sections of the
   top three (`read_resource`).
2. It sends all of that to the model, with the skill's own "Plan a day" instructions from
   `skills/learning-tracker/references/workflows.md`, so agent and model plan the same way.
3. It saves the plan through the same rules: minutes that add up, steps, sources. When the
   server refuses a plan, the model gets the reason and tries again, up to three times.

The model works in the background on the server, so you can keep using the dashboard
(or close the tab). The button stays disabled while it runs, even if you leave and come back,
and the plan appears on **Today** by itself when it's saved. If it fails, Today shows why.
The plan appears on **Changes** as *plan_with_ai*, and your agent can undo it with
`undo_last_action`. Jobs live in memory, so restarting the app stops one that is running.

**Docker and a model API on your computer:** inside the container, `127.0.0.1` is the
container itself. With Docker Desktop (Mac, Windows), use
`LT_LLM_BASE_URL=http://host.docker.internal:31415/v1`. On Linux, an API that listens only on
127.0.0.1 (as the FreeLLMAPI desktop app does) can't be reached from a container: run the
tracker without Docker (see [Local development](#local-development-without-docker)), or
make the API listen on all interfaces and use `host.docker.internal`.

### Logging a day

After a session, tell the agent what you did, or use the `log_day` prompt:

> *Log my day: read chapter 3 on networking and built a bridge network with two containers.
> About 2 hours.*

The agent stores your words, matches them to roadmap topics with a confidence score, asks
you about anything uncertain, and records the matches. The **Logs** screen shows each log
with the topics it moved (old → new level), and **Roadmap** shows today's coverage gain.
The server enforces the rules, so an over-eager agent cannot inflate your progress:

- a match below 0.7 confidence needs your confirmation;
- a log raises a topic one level at most (Introduced → Practiced → Applied), except project
  work, which can count as Applied straight away;
- logs never lower a level;
- if any match breaks a rule, nothing is recorded and the agent is told what to fix.

| Level | Credit | Meaning |
| --- | --- | --- |
| Introduced | 30% | Read or watched |
| Practiced | 65% | Exercises, small code |
| Applied | 100% | Used it in a project or taught it |

Coverage is the hours-weighted sum of these credits over the roadmap's topics.

### Changing an active goal

Once a roadmap is active, the agent cannot edit it directly. It proposes a change and you
decide. Ask *"Review my goal and suggest changes"* (the `review_goal` prompt), or accept
the agent's offer after a log mentions something outside the goal.

Each proposal lists its changes in plain words (add a module or topic, add a subtopic,
change an estimate, rename, remove) and its effect on coverage, for example
*"Coverage 23.3% → 20.2%, because the goal grows by 4 h"*. Approve or reject it in chat or
with the buttons on the **Changes** screen. Approving creates a new goal version, and
`get_goal_history` shows what changed in each one. Removed topics are hidden, not deleted:
their history stays. At most three proposals wait at once, and a title you rejected is not
proposed again unless you ask for it.

---

## Local development (without Docker)

**You need:** Python 3.12+, [uv](https://docs.astral.sh/uv/getting-started/installation/),
Node.js 20+ and npm.

Install dependencies:

```bash
make install
```

Run the backend (API + MCP on http://127.0.0.1:8765, auto-reload):

```bash
make dev-backend
```

In a second terminal, run the dashboard with hot reload on http://localhost:5173 (it proxies
`/api` and `/mcp` to the backend):

```bash
make dev-frontend
```

Without `make`, the same commands are:

```bash
cd backend && uv sync && uv run learning-tracker serve --reload
```

```bash
cd frontend && npm install && npm run dev
```

To serve the built dashboard from the backend instead, run `make build` and start the
backend with `LT_STATIC_DIR=../frontend/dist`.

### Checks

```bash
make check
```

Runs ruff, pyright and pytest for the backend, then oxlint, the TypeScript build and the Vite
build for the dashboard.

---

## Configuration

Set these in `.env` (Docker) or your shell (local). All are optional.

| Variable | Default | Meaning |
| --- | --- | --- |
| `LT_PORT` | `8765` | Port the app listens on |
| `LT_HOST` | `127.0.0.1` (`0.0.0.0` in Docker) | Interface to bind |
| `LT_DATA_DIR` | `./data` (`/data` in Docker) | Where `app.db` and `notes/` live |
| `LT_API_TOKEN` | empty | When set, `/api` and `/mcp` require `Authorization: Bearer <token>`. Open the dashboard once with `?token=<token>` |
| `LT_ALLOWED_HOSTS` | localhost variants | Host headers the MCP endpoint accepts (JSON list); add your domain on a VPS |
| `LT_STATIC_DIR` | unset (set in Docker) | Folder with the built dashboard |
| `LT_ALLOW_PRIVATE_URLS` | `false` | Let the agent ingest links on private or local addresses |
| `LT_MAX_RESOURCE_MB` | `50` | Largest file or download the ingester accepts |
| `LT_LLM_BASE_URL` | unset | OpenAI-compatible API for **Plan with AI**, e.g. `http://127.0.0.1:31415/v1` |
| `LT_LLM_API_KEY` | unset | Its key (keep it in `.env`; `.env` is not committed) |
| `LT_LLM_MODEL` | `auto` | Model name to request |
| `LT_LLM_TIMEOUT` | `180` | Seconds to wait for one model reply |
| `PUID` / `PGID` | `1000` | Docker only: owner of the files in `./data` |

---

## Your data

Everything is in `./data`:

- `app.db`: SQLite database (goals, topics, mastery history, resources and their search
  index, action log)
- `inbox/`: drop files here for the agent to ingest; they are read, never changed
- `notes/`: a git repository with one Markdown sheet per topic (diagrams in each module's
  `assets/`); every agent edit is a commit, so `git -C data/notes log` shows the history and
  `git revert` undoes a change. Search is rebuilt from these files on start.

**Back up or move hosts:** stop the app, copy `./data`, start the app on the new machine.

**Moving to a VPS:** copy the repository and `./data`, set `LT_API_TOKEN` and
`LT_ALLOWED_HOSTS`, run `docker compose up -d --build`, and put a reverse proxy with HTTPS
(for example Caddy) in front of port 8765.

---

## Project layout

```
backend/
  src/learning_tracker/
    app.py          FastAPI app: REST, SSE live updates, /mcp mount, dashboard
    mcp_server.py   Learning MCP server (the only write path for agents)
    prompts.py      Playbooks exposed as MCP prompts
    services.py     Domain rules shared by MCP tools and the API
    coverage.py     Coverage math (pure functions)
    models.py       SQLite schema (SQLModel)
    progress.py     Progress report: series, pace, streaks, module breakdown
    undo.py         undo_last_action: what each tool records and how it is reversed
    notes.py        Note sheets: diagrams, search, export
    svg.py          Allow-list SVG sanitizer
    notes_repo.py   Notes git repository (dulwich)
    ingest.py       Resource extraction: web, PDF, EPUB, YouTube, Markdown
    llm.py          Client for OpenAI-compatible model APIs
    ai_plan.py      Plan with AI: plan_day done by a model API instead of an agent
    migrations/     Alembic migrations, applied on start
    cli.py          learning-tracker serve | mcp-stdio | migrate
  tests/
frontend/           React dashboard (Vite, Tailwind)
DESIGN.md           Design system (tokens, components, rules)
PRODUCT.md          Product context for design work
.claude/skills/     Project skills for Claude Code (impeccable)
docs/plan.md        Project plan and phases
```

## Design

The dashboard follows [DESIGN.md](DESIGN.md), adapted from the Linear entry in
[VoltAgent/awesome-design-md](https://github.com/VoltAgent/awesome-design-md). UI work uses the
[impeccable](https://github.com/pbakaus/impeccable) skill, vendored in
`.claude/skills/impeccable` so Claude Code picks it up automatically in this repository.

## Troubleshooting

- **Dashboard says "Could not reach the tracker"**: check `docker compose ps` and
  `docker compose logs`.
- **"This server needs a token"**: open `http://localhost:8765/?token=<LT_API_TOKEN>` once.
- **Port 8765 already in use**: set `LT_PORT` in `.env` and update your MCP client URL.
- **Permission errors in `./data` on Linux**: set `PUID`/`PGID` to your `id -u`/`id -g`, then
  `docker compose up -d`.
- **MCP client gets "Invalid Host header"**: add the host you connect with to
  `LT_ALLOWED_HOSTS`.

- **Plan with AI says it can't reach the model API**: check `LT_LLM_BASE_URL` from where the
  app runs (`curl <url>/models`); in Docker see the note under
  [Planning a day without an agent](#planning-a-day-without-an-agent-model-api).
- **"The model's plan was refused 3 times"**: the model kept breaking a plan rule (the
  message says which). Try again, or pick a stronger model in `LT_LLM_MODEL`.

## Credits

- Design system adapted from [awesome-design-md](https://github.com/VoltAgent/awesome-design-md) (MIT).
- [impeccable](https://github.com/pbakaus/impeccable) skill by Paul Bakaus (Apache-2.0), vendored
  unmodified with its license in `.claude/skills/impeccable/`.
