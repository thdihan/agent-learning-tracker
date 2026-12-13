# Tools by job

**Bold** tools are the one-call shortcuts; prefer them.

| Job | Tools |
| --- | --- |
| Context | **`get_overview`**, `get_learner_profile`, `update_preferences`, `add_learning_note` (one line on How I learn, after the learner agreed), `list_goals` |
| Resources | **`ingest_resources`**, `ingest_resource`, `add_text_resource`, `list_inbox`, `list_resources`, `get_resource_outline`, `read_resource`, `search_resources`, `link_resources_to_goal` |
| Roadmap (draft) | **`draft_roadmap`**, `create_goal`, `set_goal_structure`, `activate_goal`, `get_goal_tree` (`detail=true` for concepts, outcomes, approach) |
| Roadmap (active) | `propose_goal_change`, `list_proposals`, `resolve_proposal`, `get_goal_history` |
| Pause | `pause_goal` (`paused=true` or `false`, needs the learner's yes): a paused goal keeps its data but gets no plans |
| Delete | `delete_goal` (permanent, needs the title and the learner's yes) |
| Focuses | `list_focuses`, **`create_focus`** (picks: modules, sections or topics by id), `add_to_focus`, **`complete_focus_item`** (records mastery now), `update_focus` (rename, target date, close or reopen; needs the learner's yes) |
| Plans (sessions) | `get_plan_candidates` (candidates carry concepts, outcomes, approach, sources), `create_daily_plan` (blocks with `steps` and `sources`), `get_plan`, `update_plan_block` |
| Logs | **`submit_log` with `matches`** (each match names the `concepts` and `outcomes` the log shows), `record_log_matches`, `mark_topic_items` (mark items from a past log), `list_logs`, `get_log` |
| Notes | `read_note_sheet`, `upsert_note_sheet`, `save_note_asset`, `list_note_sheets`, `search_notes`, `get_note_history`, `export_notes` |
| Progress | `get_progress_report`, `get_progress_snapshot` |
| Revision | `get_revision_queue` (due, overdue and the next 7 days), `record_revision` (good / hard / forgot, from the learner's words) |
| Re-plan | `get_replan_options` (move the date or cut topics, with coverage impact; `offer`), then `propose_goal_change` kind `replan` with `set_target_date` / `remove_topic` |
| Dates | `get_timeline` (module dates, hours left, warnings, what needs a date), `set_target_dates` (goal, modules and focuses in one call, after the learner agreed; one undo) |
| Quizzes | `create_quiz` (3-10 questions from the notes, each tied to a concept or outcome), `list_quizzes`, `get_quiz`, `record_quiz_attempt` (after the learner agreed; counts as a revision, marks items, `count_as_practice` raises Introduced to Practiced at 80%+) |
| Weekly review | `get_weekly_review` (computed from evidence; `first_snapshot` when there is no earlier review), `save_weekly_review` (summary + 1-3 next actions; `replace=true` after the learner agrees) |
| History | `get_action_log`, `undo_last_action` |

Playbook prompts (the client may show them as slash commands): `build_roadmap`,
`roadmap_from_video`, `plan_day`, `log_day`, `recheck_logs`, `review_goal`, `weekly_review`,
`organize_notes`.

`ingest_resources` with a YouTube link stores the video as: section 0 *About this video*
(title, channel, length, chapters, description, transcript note), then one section per chapter
(or per five minutes) whose `ref` is its time range, with `[m:ss]` markers in the text.

## Change ops for `propose_goal_change`

| op | Fields |
| --- | --- |
| `add_module` | `title`, `description`, `milestone`, `sections` (each with `topics` in full detail), `after_module_id` |
| `add_section` | `module_id`, `section` (`title`, `description`, `topics`, `subsections`), `parent_section_id` (to add a subsection), `after_id` |
| `add_topic` | `module_id`, `topic` (full detail), `section_id` (the section to add it to), `after_topic_id` |
| `edit_topic` | `topic_id` and any of `title`, `description`, `est_hours`, `concepts`, `outcomes`, `approach`, `sources` (ingested resources only); a section takes only `title` and `description` |
| `remove_topic` | `topic_id` of a topic or a whole section (soft: history is kept) |

## Limits the server enforces

- Roadmap detail: description, 3+ concepts, an outcome and an approach per topic; topics of at
  most 2 h (one topic fits one day's plan); a milestone per module. `activate_goal` refuses until met.
- Shape: module › section › optional subsection › topic. Sections nest two levels at most;
  topics hold nothing (they are atomic).
- Focuses: an agent's focus waits as "proposed" unless `learner_asked=true`; `complete_focus_item`
  needs a `note` and never lowers a level; a topic waits in one open focus at a time.
- Matches below 0.7 confidence need `learner_confirmed=true`; one level up per log except
  project evidence; logs never lower a level.
- Daily plan minutes within 10% of the hours; one plan per goal per day (`replace=true` after asking).
- Plan blocks of 15+ min need 2+ `steps`; learn and revise blocks need `sources`; source URLs must be http(s).
- At most 3 open proposals; rejected titles need `learner_requested=true`.

## Text fields

Send real line breaks in Markdown fields (`approach`, `guide_md`, `steps`), not the two
characters `\n`. The server repairs double-escaped text, but correct JSON is better.
