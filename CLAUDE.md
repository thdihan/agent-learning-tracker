# Working on this repository

Agent-driven learning tracker. Read docs/plan.md for the product and phases.

## Architecture rules

- Agents change state only through MCP tools in `backend/src/learning_tracker/mcp_server.py`.
  Tools stay thin: validation and rules live in `services.py`, shared with the REST API.
- Every tool that writes calls `services.record_action(...)`; that bumps the revision counter
  the dashboard's SSE stream watches. Forgetting it means the dashboard will not refresh.
- Agents change active goals only through learner-approved proposals (`propose_goal_change` →
  `resolve_proposal`). Never add an MCP tool that edits an active goal directly. The learner is
  the approver, so their own edits (`editing.py`, REST in `edit_api.py`, `actor="you"`) apply
  directly, keep topic ids, bump the goal version, and undo through a whole-roadmap snapshot
  (`editing.snapshot` / undo kind `roadmap`). For the learner only size is a hard rule
  (`max_topic_hours`, 2 h: one topic fits one day's plan); missing detail is a warning.
  Topic removal is soft (`Topic.removed`); use `_live`/`_leaf_topics` so removed topics drop
  out everywhere.
- Every write tool passes `undo=` to `record_action`: capture the state before the change with
  a helper in `undo.py` and add a handler there, or pass `undo.none(reason)` when it cannot
  be undone. Undo reverses strictly the newest action and stops at one it cannot undo.
- Mastery is append-only (`MasteryEvent`); undo voids events (`voided_at`) and every query
  filters voided ones out. Agent matches follow `record_log_matches`' rules; the learner sets
  any level by hand (`learner_log.py`, `set_by="you"`). Coverage is computed, never stored as truth
  (`CoverageSnapshot` is history only).
- Progress inside a topic lives in `checks.py` (`ItemCheck`, append-only like mastery, keyed by
  the item's normalized text). Log matches mark `concepts` / `outcomes`; `mark_topic_items`
  marks from a past log, quoting it; the learner ticks by hand (`POST /api/topics/{id}/items`).
  Agents reach applied (3) only with every outcome met; for the learner it is a warning.
  Note sheets keep no to-do list: `note_detail` serves the topic's open items.
- Schema change: edit `models.py`, then `cd backend && uv run python -c "from learning_tracker.migrate import autogenerate; autogenerate('<message>')"`, review the file, rename it with the next number, and give non-null columns a `server_default`
  so existing rows upgrade. `tests/test_migrations.py` upgrades a database with linked rows.
- Notes rules live in `notes.py`. SVGs from agents are untrusted: every SVG goes through
  `svg.sanitize` before it is written, and the dashboard shows them only through `<img>`.
  Notes Markdown is rendered without raw HTML, and only the sheet's own `assets/*.svg` load
  as images. Sheets on disk are the truth; `notesheet.body` is a search copy (`reindex`).
  The learner's resources and notes go through `library_api.py`: uploads are streamed with a
  size cap, checked by signature, never overwrite, and SVGs are sanitized like an agent's.
- Everything an agent does through MCP, the learner can do by hand on the dashboard. Learner
  writes go through `services`/`editing` and `record_action(..., actor="you")` like any tool,
  with an `undo=`; the dashboard shares controls from `components/Form.tsx` and `useWrite`.
  Agent rules (detail gaps, plan-block steps and sources) are refusals for agents and warnings
  for the learner; size and data integrity rules hold for both. A new MCP write tool needs a
  by-hand route and control too; add it to the table in `docs/reference.md#doing-it-by-hand`.
  Settings (`PATCH /api/profile`) send only changed fields so Changes names them.
- `ai_plan.py` does the `plan_day` job with a model API (`llm.py`, OpenAI-compatible) instead of
  an agent. It sends the skill's "Plan a day" section as instructions, so edits to that section
  change both. Model output is untrusted input: it goes through `BlockIn` and
  `create_daily_plan`, and refusals are sent back to the model to fix. The dashboard starts it as a
  background job (`start_job`, one per goal, in memory); the saved plan reaches the page through
  `record_action` and the live stream, and `GET /api/goals/{id}/plan/ai` reports the job.
- Roadmap depth is enforced in `services.roadmap_gaps`: every hour-carrying topic needs a
  description, concepts, outcomes and an approach, and is at most `max_topic_hours()` (2 h,
  `LT_MAX_TOPIC_HOURS`); `activate_goal` and proposals refuse without them. Modules are
  removed softly too (`Module.removed`). Keep `skills/learning-tracker` (the agent skill),
  `mcp_server.INSTRUCTIONS` and `prompts.py` in step when tools or rules change.
- Free text from agents goes through `services.Text` (or `clean_text`) so a double-escaped
  `\n` becomes a real newline; `goal_tree` also cleans on read for older rows. The dashboard
  renders it with `components/RichText` (lazy react-markdown, no raw HTML).
- Plan blocks of 15+ minutes need `steps`; learn and revise blocks need `sources`
  (`create_daily_plan` enforces it for agents). Day plans go deeper than the roadmap. The
  learner's own plan edits (`planning.py`) get these as `plan_warnings`; every edit records
  `undo.plan_before`, so undo restores the whole plan.
- Several goals (roadmaps) run side by side. The learner's `default_hours` is the day's total,
  shared by every goal: `services.day_budget` / `default_plan_hours` / `budget_warning` (over
  budget is a warning for everyone, never a refusal). A paused goal (`Goal.paused_at`,
  `pause_goal`) keeps its data but `check_not_paused` refuses plans for it. The dashboard
  remembers the picked goal (`useSelectedGoal`, localStorage) and Now combines every running
  goal (`isRunning`) unless one is picked.
- Prefer one-call tools for common jobs (`get_overview`, `draft_roadmap`, `ingest_resources`,
  `submit_log` with matches). An action that makes several changes records one action with an
  `undo` of kind `multi` (steps undone newest first).
- Accounts (`auth.py`, `auth_api.py`, `LT_AUTH=accounts`): every account has its own data
  space (owner: `LT_DATA_DIR`; others: `users/<id>`), picked per request by `AuthMiddleware`
  through `auth.acting_as` / `config.data_space`. Always read `get_settings()` /
  `current_settings` and `get_engine()` at call time; never capture settings, paths or an
  engine at import or build time, or one account's data leaks into another's. Background work
  runs inside `contextvars.copy_context()`. Account tables use their own registry (`AuthModel`)
  in `auth.db`, not alembic. Secrets (passwords, tokens, codes) are stored only hashed.
  Tests default to `LT_AUTH=off`; `tests/test_auth.py` covers accounts and isolation.

## Design rules

- UI work follows `DESIGN.md` (tokens mirrored in `frontend/src/index.css`) and `PRODUCT.md`.
- Use the `impeccable` skill in `.claude/skills/impeccable` for any UI design, critique, audit
  or polish. Read its `reference/craft-floor.md` before editing UI.
- Text contrast >= 4.5:1 in both themes: use `text-ink-subtle` or brighter for words;
  `ink-tertiary` is for icons and rules only. Mastery always shows a station mark
  (`StationMark`, filled by level) + a word, never colour alone.
- The dashboard follows the system light/dark setting: tokens are set in `@theme static` and
  overridden under `prefers-color-scheme: dark` in `index.css`. Check new UI in both.
- Each module is a line: take its colour from `lib/lines.ts` (`lineColor(index)`) and show it
  with `LineBullet`. Signal yellow means "you are here" only; cobalt means an action.
- Now is the home route (`/`): focuses first, then Today's session (the day plan). Roadmap is `/roadmap`.
- Roadmaps are module › section › optional subsection › atomic topic (`Topic.kind`). Only topics
  carry hours and mastery. Focuses (`focus.py`) hold topics; a focus item is done while its
  `MasteryEvent` is not voided, so undo and log undo reopen it by themselves.

## Tooling

- The dashboard uses pnpm, pinned by `packageManager` in `frontend/package.json` (corepack
  installs that version). Commit `pnpm-lock.yaml`; never add a `package-lock.json`. The
  Dockerfile installs with `--frozen-lockfile` from a BuildKit cache mount.

## Checks before committing

```bash
make check
```
