# Feature reference

How each part of the Learning Tracker works, in detail. For setup, see the
[README](../README.md); for a first-day walkthrough with screenshots, see the
[guided tour](user-guide.md).

- [What a roadmap contains](#what-a-roadmap-contains)
- [Giving the agent resources](#giving-the-agent-resources)
- [Planning a day](#planning-a-day)
- [Plan with AI (model API)](#plan-with-ai-model-api)
- [Logging a day](#logging-a-day)
- [Changing an active goal](#changing-an-active-goal)
- [Notes](#notes)
- [Progress and undo](#progress-and-undo)
- [Deleting a goal](#deleting-a-goal)
- [Several roadmaps](#several-roadmaps)
- [Doing it by hand](#doing-it-by-hand)
- [What the agent gets (MCP reference)](#what-the-agent-gets-mcp-reference)

## What a roadmap contains

A roadmap says what to learn, not just where to read about it. Every topic carries a short
description, the **concepts to understand**, what **you'll be able to do** when done, and
**how to proceed** (the order, which section to read, the exercises). Open any topic on the
Roadmap screen to see them. Broad subjects (say "Python for engineers", 20+ hours) are split
into subtopics of at most 2 hours (one topic fits one day's plan; `LT_MAX_TOPIC_HOURS`), and every module ends with a milestone you build. The server
enforces this: a draft that only points at pages lists what's missing on the Roadmap screen,
and the agent can't activate it until the detail is there. Roadmaps made before this rule
can be deepened: ask *"Review my goal and deepen the thin topics."*

## Giving the agent resources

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

## Planning a day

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

## Plan with AI (model API)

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
tracker without Docker (see [Local development](../README.md#local-development)), or
make the API listen on all interfaces and use `host.docker.internal`.

## Logging a day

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

## Changing an active goal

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

## Notes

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

## Progress and undo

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

## Deleting a goal

Ask the agent (*"Delete my Docker goal"*) or use **Delete this goal** at the bottom of the
Roadmap screen and type the goal's title to confirm. This removes the roadmap, its plans,
logs and the progress they recorded, proposals and note sheets. Resources stay in your
library, and notes stay in the notes folder's git history. It can't be undone.

## Several roadmaps

You can learn several things at once: each goal has its own roadmap, plans, logs, notes and
progress.

- **Switching:** Roadmap shows every roadmap as a tile (*New roadmap* starts another); the other
  screens have a *Roadmap* picker. The tracker remembers the one you picked last, on every screen.
- **One day, shared hours:** *Hours a day* in Settings is your total. With two or more running
  roadmaps, Today shows them all: each roadmap's plan in its own section, and how much of your
  day is planned. A new plan for a roadmap starts with the hours the others leave (or a full
  day once they have used it up). Going over is allowed, with a warning; the agent and Plan with
  AI work within the same budget. Pick *Only this roadmap* (or one in the picker) to focus on one.
- **Pause:** *Pause* on a roadmap keeps its progress and notes but leaves it out of Today and
  planning, so your hours go to the others. *Resume* brings it back. Both can be undone on
  Changes.

## Doing it by hand

Everything the agent does through MCP, you can do on the dashboard. Your edits follow the
same data rules (a topic is at most 2 hours, mastery is history you can undo) and are recorded
as yours on Changes. Where the agent is refused for missing detail (a topic without concepts,
a block without steps or sources), you get a warning instead and can save anyway.

| The agent's tool | Where you do it |
| --- | --- |
| `update_preferences` | **Settings** |
| `create_goal`, `draft_roadmap`, `set_goal_structure` | **Roadmap** → *New goal*, then *Edit roadmap*: add, edit, move, split or remove modules and topics |
| `activate_goal` | **Roadmap** → *Approve* on the draft banner |
| `propose_goal_change` | Not needed: your own edits to an active roadmap apply directly and bump its version |
| `create_daily_plan` | **Today** → *Or pick topics yourself*, *Start an empty plan*, or the calendar icon next to a topic on **Roadmap** |
| `update_plan_block` | **Today** → *Edit plan*: edit, move, add or remove blocks and the plan's details |
| `submit_log`, `record_log_matches` | **Logs** → *Log a session*, and *Set the levels yourself* on a waiting log |
| `add_text_resource`, inbox files, `link_resources_to_goal` | **Roadmap** → *Sources* → *Add a resource* (link, file, pasted text, library) |
| `upsert_note_sheet`, `save_note_asset` | **Notes** → *New sheet* or *Edit sheet*, *Add SVG diagram* |
| `resolve_proposal`, `undo_last_action` | **Changes** |
| `pause_goal` | **Roadmap** → *Pause* / *Resume* next to the roadmap's title |
| `delete_goal` | **Roadmap** → *Delete this goal* |

What stays with the agent (or Plan with AI): reading and summarising long resources,
researching sources, and turning rough notes into a clean sheet.

## What the agent gets (MCP reference)

| Kind | Names |
| --- | --- |
| One-call tools | `get_overview` (all context), `draft_roadmap` (goal + resources + roadmap), `ingest_resources` (many sources, or every inbox file), `submit_log` with `matches` (log and match together) |
| Tools | `pause_goal`, `delete_goal`, `list_inbox`, `ingest_resource`, `add_text_resource`, `list_resources`, `get_resource_outline`, `read_resource`, `search_resources`, `link_resources_to_goal`, `get_learner_profile`, `update_preferences`, `list_goals`, `create_goal`, `set_goal_structure`, `activate_goal`, `get_goal_tree`, `get_progress_snapshot`, `get_plan_candidates`, `create_daily_plan`, `get_plan`, `update_plan_block`, `submit_log`, `record_log_matches`, `list_logs`, `get_log`, `propose_goal_change`, `list_proposals`, `resolve_proposal`, `get_goal_history`, `upsert_note_sheet`, `save_note_asset`, `read_note_sheet`, `list_note_sheets`, `search_notes`, `get_note_history`, `export_notes`, `get_progress_report`, `get_action_log`, `undo_last_action` |
| Prompts (playbooks) | `build_roadmap`, `plan_day`, `log_day`, `review_goal`, `organize_notes` |
| Resources | `skill://learning-tracker/SKILL.md`, `skill://learning-tracker/references/{roadmap-quality,workflows,tools}.md` |

A good first message: *"Use the build_roadmap prompt with these resources: …"*. The agent
creates a draft goal, shows you the roadmap, and activates it only after you approve.
