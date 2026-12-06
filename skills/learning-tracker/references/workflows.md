# Workflows

Each workflow lists the fewest calls that do the job. Arguments in `code`; the server's
docstrings have the full details.

## First conversation

1. `get_overview`.
2. If `profile_hint` mentions UTC, or the learner hasn't told you their hours: ask once, in one
   message, for time zone, usual hours per day, preferred time window and level. Save with
   `update_preferences` (`timezone` is an IANA name such as `Asia/Dhaka`).
3. If there are no goals, ask what they want to learn, by when, how many hours a week, and
   what resources they have.

## Build a roadmap

1. **Read the resources** in one call: `ingest_resources(sources=[links…, "inbox:*"])`. Pasted
   text goes in with `add_text_resource`. Tell the learner about any in `failed` and carry on.
2. **Understand them.** Each result has an outline. `read_resource(resource_id, section)` the
   parts that set the scope; `search_resources(query)` to find where a concept lives. If a
   resource is a guideline that points to other material, use those pointers as sources and
   write the topic content yourself.
3. **Draft in one call:** `draft_roadmap(title, modules, description, target_date,
   hours_per_week, resource_ids)`. Follow [roadmap-quality.md](roadmap-quality.md).
4. **Check `gaps`.** If any, fix them and call `draft_roadmap(goal_id=…, …)` again before
   showing the learner.
5. **Show `outline`** with the total hours and whether it fits their time. Ask for changes.
6. **Revise** with `draft_roadmap(goal_id=…)` (send the whole roadmap each time).
7. **Activate** with `activate_goal(goal_id, learner_approved=true)` only after a clear yes.

## Plan a day

1. `get_plan_candidates(goal_id)`: ranked topics with reasons, their defaults, the last 7 days
   and pace, and whether today already has a plan.
2. Ask only for what's missing (hours, window, mode, level); offer their defaults. If a plan
   exists, ask before replacing it.
3. `create_daily_plan(goal_id, hours, blocks, mode, window, summary)`. 2–6 blocks; minutes add
   up to hours × 60 (within 10%). Each block: a concrete title, the `topic_id`, a
   `deliverable` they can check off (take it from the topic's outcomes), a `reason`, and the
   exact section to use when the topic has sources.
4. Reply with the blocks as a short timed list. They tick blocks on **Today**.

## Log a session

1. Know the topics: `get_goal_tree(goal_id)` (or the topic list `submit_log` returns).
2. Match their words to leaf topics: level 1 introduced (read, watched), 2 practiced
   (exercises, small code), 3 applied (a project, or taught it). One level up at most per log,
   except project evidence. Give a confidence and quote the evidence.
3. Ask about any match below 0.7, and about planned blocks they didn't mention.
4. **One call:** `submit_log(goal_id, raw_text=<their exact words>, hours, matches=[…])`.
   Set `learner_confirmed=true` only on matches they confirmed. (Without `matches` it only
   stores the log; then call `record_log_matches`.)
5. Reply in 2–3 lines: what moved, today's gain, the new total. If they did something
   worthwhile outside the roadmap, offer a proposal.

## Organise notes

1. `read_note_sheet(topic_id)` and merge: never drop their content.
2. `upsert_note_sheet(topic_id, markdown)`: `# Title`, a two-line summary, key concepts (match
   the topic's concepts), worked examples in fenced code with a language, a ```mermaid
   diagram or an `<svg>` where structure helps, common mistakes, sources.
3. If the notes span topics, split them and write one sheet per topic.

## Review and change an active goal

1. `get_goal_tree(goal_id, detail=true)`, `list_logs(goal_id, limit=20)`,
   `list_proposals(goal_id)`.
2. Look for: things they keep doing that aren't in the roadmap (`new`), topics they want more
   of (`deepen`), missing prerequisites (`gap`), estimates far from reality or topics no
   longer needed (`adjust`), and thin topics without concepts (`deepen`).
3. At most three proposals, most useful first; never re-propose a rejected title unless they
   ask. `propose_goal_change(goal_id, title, reason, kind, changes)`.
4. Show each with its coverage impact. Record the decision with
   `resolve_proposal(proposal_id, approve, learner_confirmed=true, note=<their reason>)`.
   They can also decide on the **Changes** screen.

## Progress

`get_progress_report(goal_id)`. Lead with the status (on track / behind / past due) and the
projected finish against the target date, then this week's gain, hours and streak. Pace is in
roadmap hours (estimates weighted by mastery), so it counts learning, not time spent. If
they're behind, suggest the hours per week needed or a later target.

## Undo

1. `undo_last_action()` previews and changes nothing.
2. Tell the learner what would be undone; on yes, `undo_last_action(confirm=true)`.
3. Repeat to step further back. It stops at anything that can't be undone (an approved
   proposal: propose the reverse; a deleted goal: gone).

## Delete a goal

1. `get_progress_snapshot(goal_id)` and tell them what goes: the roadmap, N logs and the
   mastery they recorded, plans, proposals and note sheets. Resources stay in the library.
   Notes remain in the notes git history. It can't be undone.
2. On an explicit yes: `delete_goal(goal_id, confirm_title=<the goal's title>,
   learner_confirmed=true)`.
3. They can also delete it on the dashboard (Roadmap → bottom of the page).
