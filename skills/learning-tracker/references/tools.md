# Tools by job

**Bold** tools are the one-call shortcuts; prefer them.

| Job | Tools |
| --- | --- |
| Context | **`get_overview`**, `get_learner_profile`, `update_preferences`, `list_goals` |
| Resources | **`ingest_resources`**, `ingest_resource`, `add_text_resource`, `list_inbox`, `list_resources`, `get_resource_outline`, `read_resource`, `search_resources`, `link_resources_to_goal` |
| Roadmap (draft) | **`draft_roadmap`**, `create_goal`, `set_goal_structure`, `activate_goal`, `get_goal_tree` (`detail=true` for concepts, outcomes, approach) |
| Roadmap (active) | `propose_goal_change`, `list_proposals`, `resolve_proposal`, `get_goal_history` |
| Pause | `pause_goal` (`paused=true` or `false`, needs the learner's yes): a paused goal keeps its data but gets no plans |
| Delete | `delete_goal` (permanent, needs the title and the learner's yes) |
| Plans | `get_plan_candidates` (candidates carry concepts, outcomes, approach, sources), `create_daily_plan` (blocks with `steps` and `sources`), `get_plan`, `update_plan_block` |
| Logs | **`submit_log` with `matches`**, `record_log_matches`, `list_logs`, `get_log` |
| Notes | `read_note_sheet`, `upsert_note_sheet`, `save_note_asset`, `list_note_sheets`, `search_notes`, `get_note_history`, `export_notes` |
| Progress | `get_progress_report`, `get_progress_snapshot` |
| History | `get_action_log`, `undo_last_action` |

Playbook prompts (the client may show them as slash commands): `build_roadmap`, `plan_day`,
`log_day`, `review_goal`, `organize_notes`.

## Change ops for `propose_goal_change`

| op | Fields |
| --- | --- |
| `add_module` | `title`, `milestone`, `guide_md`, `topics` (full detail), `after_module_id` |
| `add_topic` | `module_id`, `topic` (full detail), `parent_topic_id` (to add a subtopic), `after_topic_id` |
| `edit_topic` | `topic_id` and any of `title`, `description`, `est_hours`, `concepts`, `outcomes`, `approach`, `sources` (ingested resources only) |
| `remove_topic` | `topic_id` (soft: history is kept) |

## Limits the server enforces

- Roadmap detail: description, 3+ concepts, an outcome and an approach per hour-carrying topic;
  leaves of at most 2 h (one topic fits one day's plan); a milestone per module. `activate_goal` refuses until met.
- Topics nest one level (topic → subtopics).
- Matches below 0.7 confidence need `learner_confirmed=true`; one level up per log except
  project evidence; logs never lower a level.
- Daily plan minutes within 10% of the hours; one plan per goal per day (`replace=true` after asking).
- Plan blocks of 15+ min need 2+ `steps`; learn and revise blocks need `sources`; source URLs must be http(s).
- At most 3 open proposals; rejected titles need `learner_requested=true`.

## Text fields

Send real line breaks in Markdown fields (`approach`, `guide_md`, `steps`), not the two
characters `\n`. The server repairs double-escaped text, but correct JSON is better.
