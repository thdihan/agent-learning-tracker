<div align="center">

<img src="frontend/public/favicon.svg" width="72" height="72" alt="">

# Learning Tracker

**Your AI study coach, with a dashboard that keeps it honest.**

Tell an AI agent what you want to learn. It reads your books, courses and links, builds a
detailed roadmap, plans each day, and tracks what you actually learned, all in a live
dashboard you own.

[![CI](https://github.com/thdihan/agent-learning-tracker/actions/workflows/ci.yml/badge.svg)](https://github.com/thdihan/agent-learning-tracker/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-3776ab?logo=python&logoColor=white)
![React 19](https://img.shields.io/badge/react-19-149eca?logo=react&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-server-5e6ad2)
![Docker](https://img.shields.io/badge/docker-one%20image-2496ed?logo=docker&logoColor=white)

[Quick start](#quick-start) · [Connect your agent](#connect-your-agent) ·
[Plan with AI](#plan-with-ai-no-agent-needed) · [Guided tour](docs/user-guide.md) ·
[Feature reference](docs/reference.md)

<br>

<img src="docs/images/tour/03-today.png" alt="The Today screen: a two-hour plan in time-boxed blocks, each with numbered steps, the sources to use and a 'done when' line" width="880">

</div>

<br>

## Why

Most study plans die in a notes app. Learning Tracker lets an agent do the tedious part,
turning a pile of resources into a syllabus and a syllabus into today's two hours, while the
server makes sure nothing gets faked:

- **Roadmaps with real content.** Every topic lists the concepts to understand, what you'll
  be able to do, and how to get there. A topic that only says "see chapter 1" is refused.
- **Days planned in detail.** Each block has concrete steps, the exact pages, timestamps or
  links to use, and a "done when" check.
- **Progress you earned.** Mastery moves only from your own words in a log. Uncertain
  matches need your confirmation, and a level can rise one step at a time.
- **You stay in charge.** The agent proposes changes to an active roadmap; you approve
  them. Anything the agent can do, you can also do by hand on the dashboard, and every
  action can be undone.
- **Your data, your machine.** One Docker container, SQLite, and notes in a plain git repo.

## Features

| | |
| --- | --- |
| 🗺️ **Roadmaps** | Modules, sections and atomic topics with concepts, outcomes, an approach and cited sources, built from your resources |
| 📚 **Resources** | Reads web pages, PDFs, EPUBs, YouTube videos (chapters and timestamped transcripts) and dropped files, with outlines and full-text search |
| 🎯 **Now** | Focuses: short-term goals picked from any module, section or topic. Ticking a topic updates the roadmap at once |
| 📅 **Today's session** | An optional day plan: time-boxed blocks with steps and sources. Tick or skip as you go |
| ✨ **Plan with AI** | One button plans the day through any OpenAI-compatible API (FreeLLMAPI, OpenRouter, Ollama), no agent needed |
| 🔁 **Revision** | Learned topics come back after 1, 3, 7, 21 and 60 days; say how well you remembered and the next one moves. Due topics go into day plans as short revise blocks |
| 📆 **Dates and calendar** | Target dates on goals, modules and focuses, a timeline that says when they don't fit, and a private calendar link for your day plans, deadlines and revisions |
| 🧭 **Re-plan** | Behind your target date? Move the date or cut topics you haven't started, and see what each does to coverage before you choose |
| 🧠 **How I learn** | A page in Settings on how you learn best. Your agent, Plan with AI and quiz generation all follow it |
| ❓ **Quizzes** | Short quizzes on a topic, written from your notes by your agent, by you, or with AI. A result counts as a revision and ticks what you got right |
| ✍️ **Logs** | Say what you did in plain words; the agent matches it to topics and the server checks the rules |
| 📈 **Progress** | A weekly review (what moved, what is stuck, what comes next), coverage over time, hours, streaks, and whether you're on track for your target date |
| 📝 **Notes** | One Markdown sheet per topic, with Mermaid diagrams, maths and code. Every edit is a git commit. Export to PDF or Markdown |
| 🔁 **Changes & undo** | Proposals with their effect on coverage, approved by you; step-by-step undo |
| 🧭 **Several roadmaps** | Learn more than one thing: switch between roadmaps, see one combined day that shares your daily hours, and pause a roadmap without losing it |
| ✋ **By hand** | Build or edit roadmaps, pick topics into today's plan, edit blocks, log sessions, set levels, add resources, write notes and change settings yourself ([how](docs/reference.md#doing-it-by-hand)) |

<table>
  <tr>
    <td width="50%" valign="top"><img src="docs/images/tour/02-draft-roadmap.png" alt="Roadmap screen with a draft waiting for approval"></td>
    <td width="50%" valign="top"><img src="docs/images/tour/07-progress.png" alt="Progress screen: on-track sentence, coverage chart and hours logged"></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Roadmap</b>: a draft waits for your approval</sub></td>
    <td align="center"><sub><b>Progress</b>: pace against your target date</sub></td>
  </tr>
  <tr>
    <td width="50%" valign="top"><img src="docs/images/tour/05-notes.png" alt="Notes screen showing a topic sheet with a diagram"></td>
    <td width="50%" valign="top"><img src="docs/images/tour/06-changes.png" alt="Changes screen with a proposal and its coverage impact"></td>
  </tr>
  <tr>
    <td align="center"><sub><b>Notes</b>: one sheet per topic, versioned in git</sub></td>
    <td align="center"><sub><b>Changes</b>: approve what the agent proposes</sub></td>
  </tr>
</table>

## How it works

```mermaid
flowchart LR
    you(["You"]) -- chat --> agent["AI agent<br/>Claude Code · Claude Desktop<br/>Antigravity · any MCP client"]
    agent -- MCP tools --> server
    you -- "edits, approvals,<br/>Plan with AI" --> dash
    subgraph app ["Learning Tracker (one Docker container)"]
        server["MCP server + FastAPI<br/>rules live here"]
        db[("SQLite")]
        notes[("notes/<br/>git repo")]
        dash["Live dashboard"]
        server --- db
        server --- notes
        server -- live updates --> dash
    end
    server -. "Plan with AI" .-> llm["Model API<br/>FreeLLMAPI · OpenRouter · Ollama"]
```

You talk to the agent in the client you already use. The agent changes your goals, plans,
logs and notes only through the tracker's **MCP tools**, and the server enforces the rules
(roadmap depth, plan detail, honest mastery). The dashboard updates live. For days when you
don't want to spend agent tokens, **Plan with AI** calls a model API directly with the same
instructions and rules. And you can skip both: every job has a by-hand version on the
dashboard, recorded as yours and undoable like the agent's.

---

## Quick start

**You need** [Git](https://git-scm.com/downloads) and
[Docker Desktop](https://www.docker.com/products/docker-desktop/) (or Docker Engine with
Compose).

```bash
git clone https://github.com/thdihan/agent-learning-tracker.git
```

```bash
cd agent-learning-tracker && cp .env.example .env
```

```bash
docker compose up -d --build
```

Open **http://localhost:8765**. On Linux, first set `PUID`/`PGID` in `.env` to your
`id -u`/`id -g` so the files in `./data` belong to you.

<details>
<summary><b>Try it with demo data first</b></summary>

<br>

```bash
docker exec -u 1000:1000 learning-tracker learning-tracker demo
```

You get **Demo: AI engineer foundations** (an active roadmap with 17 detailed topics, three
weeks of logs, today's plan, a note sheet and a waiting proposal) and **Demo: Kubernetes
basics** (a draft to approve, change or delete). Add `--reset` to start over. Delete both from
the bottom of the Roadmap screen when you're done; your own goals are never touched.
Without Docker: `cd backend && uv run learning-tracker demo`.

</details>

<details>
<summary><b>Update, stop, back up</b></summary>

<br>

- **Update:** `git pull`, then `docker compose up -d --build`. Migrations run on start.
- **Stop:** `docker compose down`. Your data stays in `./data`.
- **Back up or move:** copy `./data`. See [Your data](#your-data).

</details>

> [!TIP]
> New here? The [first-day guided tour](docs/user-guide.md) walks through install, a first
> roadmap, a plan, a log, notes and progress, with screenshots.

---

## Connect your agent

The MCP endpoint is **`http://localhost:8765/mcp`** (Streamable HTTP). It needs your
**agent token**: sign in to the dashboard, open **Settings → Agent tokens**, give the token a
name and select *Create token*. Copy it then, because it is shown once. Your agent then sends
`Authorization: Bearer <token>` and sees only your data. Make one token per agent or device,
so you can revoke one without the others. (Settings also shows a ready `.mcp.json` snippet.)

<details open>
<summary><b>Claude Code</b></summary>

<br>

```bash
claude mcp add --transport http --scope user learning-tracker http://localhost:8765/mcp --header "Authorization: Bearer <token>"
```

Then ask: *"Show me my learning
goals."*

</details>

<details>
<summary><b>Claude Desktop</b></summary>

<br>

Add this to `claude_desktop_config.json` (Settings → Developer → Edit Config) and restart. It
runs the MCP server inside the running container over stdio:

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

Use your `PUID:PGID` instead of `1000:1000` if you changed them. This needs no token: it
works in the owner's data. For another account, add `"--user", "<their email>"` to `args`.

</details>

<details>
<summary><b>Antigravity</b></summary>

<br>

Add to `mcp_config.json` (the CLI reads `~/.gemini/config/mcp_config.json`; a project can use
`.agents/mcp_config.json`):

```json
{
  "mcpServers": {
    "learning-tracker": {
      "serverUrl": "http://localhost:8765/mcp",
      "headers": { "Authorization": "Bearer <token>" }
    }
  }
}
```

See
[Antigravity's MCP docs](https://antigravity.google/docs/mcp) if your version uses another path.

</details>

<details>
<summary><b>Any other MCP client</b></summary>

<br>

Use the HTTP URL above with the `Authorization: Bearer <token>` header, or run a stdio server:
`learning-tracker mcp-stdio` (local install) or
`docker exec -i -u 1000:1000 learning-tracker learning-tracker mcp-stdio` (Docker). Add
`--user <email>` to work in an account other than the owner's.

</details>

### Install the agent skill (recommended)

[`skills/learning-tracker`](skills/learning-tracker/SKILL.md) teaches any agent to coach you
with this tracker: which tool to call for each job (usually one or two), how to build a
detailed roadmap, how to research a day's plan, how to suggest topics and sources, and the
rules (never invent progress, ask before approving or deleting).

| Client | How |
| --- | --- |
| Claude Code | `cp -r skills/learning-tracker ~/.claude/skills/` |
| Claude Desktop / claude.ai | Download **http://localhost:8765/api/skill.zip** and add it in the skills settings |
| Other skill-aware agents | Copy the folder to where they load `SKILL.md` folders from |
| No skill support | Nothing to do: the server sends condensed instructions on connect and serves the skill as MCP resources |

### Talk to it

| Say | What happens |
| --- | --- |
| *"I want to learn Kubernetes by March. Here's my book and a course link."* | Reads the resources, drafts a detailed roadmap, shows it for your approval |
| *"Looks good, approve it."* | Activates the roadmap; progress starts counting |
| *"Plan my day: 2 hours this evening."* | Researches today's slice and writes blocks with steps and sources |
| *"Log my day: read chapter 3 and built a bridge network. About 2 hours."* | Matches your words to topics, asks about anything uncertain, updates coverage |
| *"Organise these notes into my sheet for networking."* | Writes a clean Markdown sheet with examples and a diagram |
| *"How am I doing?"* | On track or behind, projected finish, this week's gain |
| *"What else should I learn? Is there a better source?"* | Proposes new topics or sources for you to approve |
| *"Undo that."* | Shows what it would undo, then undoes it once you agree |

The playbook prompts `build_roadmap`, `roadmap_from_video`, `plan_day`, `log_day`, `review_goal` and
`organize_notes` do the same jobs step by step. The full tool list is in the
[MCP reference](docs/reference.md#what-the-agent-gets-mcp-reference).

---

## Plan with AI (no agent needed)

Want a plan without opening an agent, or without spending paid tokens? Point the tracker at
any OpenAI-compatible API, such as [FreeLLMAPI](https://github.com/tashfeenahmed/freellmapi),
OpenRouter, Ollama or LM Studio. Put this in `.env` and restart:

```bash
LT_LLM_BASE_URL=http://127.0.0.1:31415/v1   # a bare host gets /v1 added
LT_LLM_API_KEY=your-key                     # sent as "Authorization: Bearer <key>"
LT_LLM_MODEL=auto                           # FreeLLMAPI routes "auto"; or a model id
```

**Now** then shows **Plan with AI** (or **Replan with AI** next to a plan). The app does
what the agent would: it ranks your next topics, reads their cited sections, and sends them
to the model with the skill's own *Plan a day* instructions. The plan is checked against the
same rules, and refusals go back to the model to fix. Generation runs in the background, so
you can keep using the app; the plan appears by itself when it's ready.

> [!IMPORTANT]
> **Docker and a model API on your computer:** inside the container, `127.0.0.1` is the
> container itself. On Docker Desktop (Mac, Windows) use
> `http://host.docker.internal:31415/v1`. On Linux, an API that listens only on 127.0.0.1
> (like the FreeLLMAPI desktop app) can't be reached from a container: run the tracker
> [without Docker](#local-development) instead.

More in the [feature reference](docs/reference.md#plan-with-ai-model-api).

---

## Configuration

All settings are optional. Put them in `.env` (Docker) or your shell.

| Variable | Default | Meaning |
| --- | --- | --- |
| `LT_PORT` | `8765` | Port the app listens on |
| `LT_HOST` | `127.0.0.1` (`0.0.0.0` in Docker) | Interface to bind |
| `LT_DATA_DIR` | `./data` (`/data` in Docker) | Where `app.db` and `notes/` live |
| `LT_AUTH` | `accounts` | `accounts`: sign-in, one private tracker per account. `off`: no accounts, one shared tracker (the old single-user mode) |
| `LT_REGISTRATION` | `open` | `closed` lets nobody sign up after the first account; add people with `learning-tracker add-user` |
| `LT_SESSION_DAYS` | `30` | How long a dashboard sign-in lasts |
| `LT_SMTP_HOST` | unset | Mail server for password reset codes. Unset: the code is written to the server log |
| `LT_SMTP_PORT` | `587` | Its port |
| `LT_SMTP_SECURITY` | `starttls` | `starttls`, `ssl` (port 465) or `none` |
| `LT_SMTP_USER` / `LT_SMTP_PASSWORD` | unset | Mail login. For Gmail, an [app password](#password-reset-email) |
| `LT_SMTP_FROM` | `LT_SMTP_USER` | Sender address |
| `LT_API_TOKEN` | empty | Legacy shared token. With accounts it acts as the owner (prefer per-account agent tokens); with `LT_AUTH=off` it guards `/api` and `/mcp`, and the dashboard opens once with `?token=<token>` |
| `LT_ALLOWED_HOSTS` | localhost variants | Host headers the MCP endpoint accepts (JSON list); add your domain on a VPS |
| `LT_STATIC_DIR` | unset (set in Docker) | Folder with the built dashboard |
| `LT_ALLOW_PRIVATE_URLS` | `false` | Let the agent ingest links on private or local addresses |
| `LT_MAX_RESOURCE_MB` | `50` | Largest file or download the ingester accepts |
| `LT_LLM_BASE_URL` | unset | OpenAI-compatible API for **Plan with AI** |
| `LT_LLM_API_KEY` | unset | Its key. `.env` is git-ignored, so keep the key there |
| `LT_LLM_MODEL` | `auto` | Model name to request |
| `LT_LLM_TIMEOUT` | `180` | Seconds to wait for one model reply |
| `PUID` / `PGID` | `1000` | Docker only: owner of the files in `./data` |

## Accounts

The first visit asks you to **create an account**. The first account is the **owner**: it keeps
any goals and notes already in `./data`, so an existing tracker carries over. Everyone else who
signs up gets their own empty tracker: their own goals, plans, logs, resources and notes, and
their own agent tokens. Nobody sees anyone else's data, on the dashboard or through MCP.

- **Close sign-ups:** set `LT_REGISTRATION=closed`, then add people from the command line:
  `docker exec -it -u 1000:1000 learning-tracker learning-tracker add-user ana@example.com`.
- **List accounts:** `learning-tracker users`.
- **Forgot password:** *Forgot password?* on the sign-in screen emails a 6-digit code (valid
  15 minutes). Without mail set up, the code is written to the server log
  (`docker compose logs | grep code`). An admin can also run `learning-tracker reset-password <email>`.
- **Change password, name, sign out:** Settings → Account. Changing or resetting a password
  signs out every other device.
- **Single user, no sign-in:** `LT_AUTH=off` gives the old behaviour: one tracker, no accounts.

### Password reset email

Any SMTP server works. With Gmail, turn on 2-Step Verification, create an **app password** at
<https://myaccount.google.com/apppasswords> and put it in `.env` (never your normal password):

```bash
LT_SMTP_HOST=smtp.gmail.com
LT_SMTP_PORT=587
LT_SMTP_USER=you@gmail.com
LT_SMTP_PASSWORD=abcdefghijklmnop
```

Then restart: `docker compose up -d`.

## Your data

Everything lives in `./data`:

```
data/
├── auth.db    accounts, sign-ins, agent tokens (hashed) and reset codes
├── app.db     the owner's goals, topics, mastery history, plans, resources and their search index, action log
├── inbox/     drop PDFs, EPUBs, Markdown or text here, then ask the agent to ingest them
├── notes/     a git repo, one Markdown sheet per topic; every edit is a commit
└── users/<id>/   every other account's own app.db, inbox/ and notes/
```

- **Back up or move hosts:** stop the app, copy `./data`, start it on the new machine.
- **Notes history:** `git -C data/notes log` shows every change; `git revert` undoes one.
- **On a VPS:** copy the repo and `./data`, set `LT_ALLOWED_HOSTS` (and `LT_REGISTRATION=closed`
  once your accounts exist), run
  `docker compose up -d --build`, and put a reverse proxy with HTTPS (such as Caddy) in front
  of port 8765.

---

## Local development

**You need** Python 3.12+, [uv](https://docs.astral.sh/uv/getting-started/installation/),
Node.js 20+ and [pnpm](https://pnpm.io/installation) (`corepack enable pnpm` gives you the
version the project pins; `make` also falls back to `corepack pnpm`).

```bash
make install
```

```bash
make dev-backend
```

```bash
make dev-frontend
```

The backend (API + MCP) runs on http://127.0.0.1:8765 with auto-reload. The dashboard runs
with hot reload on http://localhost:5173 and proxies `/api` and `/mcp` to the backend. To serve
the built dashboard from the backend instead, run `make build` and start the backend with
`LT_STATIC_DIR=../frontend/dist`.

Before committing, run `make check`: ruff, pyright and pytest for the backend; oxlint, the
TypeScript build and the Vite build for the dashboard.

<details>
<summary><b>Project layout</b></summary>

<br>

```
backend/src/learning_tracker/
  app.py          FastAPI app: REST, live updates (SSE), /mcp mount, dashboard
  mcp_server.py   Learning MCP server, the only write path for agents
  services.py     Domain rules shared by MCP tools and the API
  prompts.py      Playbooks exposed as MCP prompts
  ai_plan.py      Plan with AI: the plan_day job done by a model API, in the background
  llm.py          Client for OpenAI-compatible model APIs
  coverage.py     Coverage math (pure functions)
  progress.py     Progress report: series, pace, streaks, modules
  undo.py         What each write records and how it's reversed
  ingest.py       Resource extraction: web, PDF, EPUB, YouTube, Markdown
  notes.py        Note sheets: diagrams, search, export
  notes_repo.py   Notes git repository (dulwich)
  svg.py          Allow-list SVG sanitizer
  models.py       SQLite schema (SQLModel); migrations/ applied on start
  cli.py          learning-tracker serve | mcp-stdio | migrate | demo
frontend/         React dashboard (Vite, TypeScript, Tailwind)
skills/           The learning-tracker agent skill
docs/             Guided tour, feature reference, project plan
DESIGN.md         Design system; PRODUCT.md: product context
```

</details>

## Troubleshooting

| Problem | Fix |
| --- | --- |
| Dashboard says *"Could not reach the tracker"* | Check `docker compose ps` and `docker compose logs` |
| Agent gets *"Sign in to continue"* (401) | It has no agent token or a revoked one. Create one in Settings → Agent tokens |
| No reset email arrives | Check `LT_SMTP_*` and the server log; without SMTP the code is in the log |
| *"This server needs a token"* (`LT_AUTH=off`) | Open `http://localhost:8765/?token=<LT_API_TOKEN>` once |
| Port 8765 is in use | Set `LT_PORT` in `.env` and update your MCP client URL |
| Permission errors in `./data` (Linux) | Set `PUID`/`PGID` to your `id -u`/`id -g`, then `docker compose up -d` |
| MCP client gets *"Invalid Host header"* | Add the host you connect with to `LT_ALLOWED_HOSTS` |
| Plan with AI: *"Connection refused"* | In Docker, use `host.docker.internal` instead of `127.0.0.1` (see the note [above](#plan-with-ai-no-agent-needed)) |
| Plan with AI: *"refused 3 times"* | The model kept breaking a plan rule (the message says which). Try again or set a stronger `LT_LLM_MODEL` |

## Status

Phase 1 is built: resources, roadmaps, daily plans, logs and coverage, proposals, notes with
export, progress, undo, and Plan with AI. Phase 2 has started with weekly reviews, spaced
revision, quizzes from notes, dates with a calendar feed, re-planning when behind and a "How I
learn" page; next comes capture from recordings. See [docs/plan.md](docs/plan.md).

## Credits

- Design system: the project's own "Transit line" world, see [DESIGN.md](DESIGN.md). Fonts:
  [Overpass](https://overpassfont.org) (OFL), Inter (OFL) and JetBrains Mono (OFL), self-hosted
  through Fontsource.
- [impeccable](https://github.com/pbakaus/impeccable) skill by Paul Bakaus (Apache-2.0),
  vendored unmodified with its license in `.claude/skills/impeccable/`.
