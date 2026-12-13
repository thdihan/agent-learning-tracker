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

## Roadmap from a YouTube video

The learner pastes a link ("make me a roadmap from this video"). The tracker reads the video
itself; your job is to turn an hour of talk into atomic topics the learner can tick off.

1. **Read it:** `ingest_resources(sources=["<link>"])`. Any YouTube form works (`watch?v=`,
   `youtu.be/`, `shorts/`, `live/`, with or without `&t=`). A playlist link is not one video:
   ask for the video links, or the ones they want, and ingest them together.
2. **Read "About this video"** (`read_resource(id, section=0)`): title, channel, length, the
   chapter list, the description (often a syllabus, links to code, prerequisites) and what
   the transcript is. Tell the learner in one line what you found ("1 h 52 min course by X,
   14 chapters, English captions").
   - `Transcript: none`: say so. Build from the chapters, the description and what you know
     of the subject, and ask whether they have slides, notes or the course page to add.
   - Automatic or machine-translated captions: names and terms may be misheard
     ("pie test" is pytest). Spell them correctly in the roadmap.
3. **Read the whole transcript, section by section**, not just the chapter titles:
   `read_resource(id, section=i)` for every section, and again with `from_chunk=next_chunk`
   while `next_chunk` is set. The `ref` of each section is its time range; `[m:ss]` markers
   in the text are about a minute apart. Note what is taught where: each concept, demo, code
   example and exercise, with its time, plus what the video assumes the learner already knows
   and what it leaves out.
4. **Ask once** for anything you still need: target date, hours per week, level, and whether
   they want to follow along or master the subject.
5. **Shape it.** The video's structure is a guide, not the roadmap:
   - A video under about an hour is usually one module; a long course (3–10 h) has modules by
     stage, each ending in something they build.
   - Chapters become sections (or topics, when a chapter teaches one thing). Use the
     transcript to split a long chapter where the subject changes.
   - Each distinct thing taught is one atomic topic, named for what is learned ("List
     comprehensions"), never "Part 3" or a chapter number.
   - Skip intros, outros, sponsor segments and "subscribe" talk. Merge tiny chapters into
     their neighbours.
   - Add what the video lacks: practice exercises, a milestone per module, and a "Before you
     start" section if it assumes prerequisites the learner does not have.
6. **Fill each topic** (see [roadmap-quality.md](roadmap-quality.md)):
   - Concepts: what this stretch of video actually explains, plus what is needed but skipped.
   - Approach: "1. Watch 14:40–22:05 (https://youtu.be/<id>?t=880). 2. Pause and redo the
     demo yourself. 3. Exercise: …". Seconds for the link: h × 3600 + m × 60 + s.
   - Source: `{"resource_id": id, "section": <chapter index>, "note": "14:40–22:05"}`.
   - `est_hours`: watching time × 2–3 (pausing, typing along, exercises), more for beginners,
     at most 2 h per topic. A 40-minute stretch with code is about two topics.
7. **Draft and show:** `draft_roadmap(title, modules, …, resource_ids=[id])`, fix `gaps`, then
   show the outline with the total hours next to the video's length ("1 h 52 min of video,
   14 h of study") and whether it fits their week. Revise until they approve; `activate_goal`.
8. Offer a first focus (the first section) if they want to start now.

## Focuses

A focus is the learner's short-term goal ("OOP this week", "finish module 2"). It has no daily
deadline: they work through it over as many days as it takes, and ticking a topic off records
its mastery at once, so the roadmap and coverage move straight away. The dashboard's home
screen (**Now**) shows the open focuses.

1. **Make one when they ask:** "this week I want to do OOP" → `get_goal_tree` to find the ids →
   `create_focus(goal_id, picks=[{"kind": "section", "id": …}], title, target_date,
   learner_asked=true)`. Picks can be a whole module, a section (with its subsections) or single
   topics. Without `learner_asked` it waits as "proposed" for them to start on the dashboard:
   use that to *suggest* a focus ("your logs keep coming back to async: want a focus on it?").
2. **They finished something:** "I'm done with constructors" → `list_focuses` →
   `complete_focus_item(item_id, note="what they built or explained")`. The default level is
   the item's target (one above where the topic was). A long session report goes through
   `submit_log` with matches instead; a match that reaches an item's target finishes it too.
3. **Another round:** "go over classes again" → `create_focus` with that topic or section. A
   topic finished before comes back as round 2 and aims one level higher (introduced →
   practiced → applied; applied stays applied as a review).
4. **Close or reopen** with `update_focus(changes={"status": "closed"}, learner_confirmed=true)`
   after they said so. A topic waits in one open focus at a time.

Plan sessions from the focus: `get_plan_candidates` lists unfinished topics, and the next
topics of an active focus are the best ones to plan.

## Dates

Goals, modules and focuses can each have a target date. They are the learner's: suggest dates,
never invent a deadline.

1. `get_timeline(goal_id)` shows each module's roadmap hours left, the learner's weekly hours
   (`hours_per_week`: their own setting, or their recent pace) and what `needs_a_date`.
2. Suggest dates in roadmap order: each module ends after `hours_left / hours_per_week` weeks,
   starting from today or the previous module's date, rounded to a day they can plan around
   (a Sunday, say). If the goal's target date can't hold that, say so and offer a later target or
   fewer hours, as a choice for them.
3. On their yes, `set_target_dates(goal_id, learner_agreed=true, goal=…, modules=[…],
   focuses=[…])` in one call. Read back its warnings (after the goal, out of order, overdue,
   behind) in plain words. One undo puts every date back.
4. `get_overview`'s `dates` lists what is due in the next 14 days or overdue, and how many things
   still need a date: mention the nearest one when you plan or review.
5. The learner can add their plans and dates to their calendar app from **Settings → Calendar**
   (a private link). You can't make that link for them.

## Re-plan when behind

When a goal falls behind its target date, offer a way back once. `get_overview` shows
`replan_offer: true` on a goal that is behind (or past its date) with no re-plan waiting and none
rejected in the last 7 days. While it is false, don't bring it up unless they ask.

1. `get_replan_options(goal_id)`. Lead with its `sentence` (the pace in one line).
2. Give both options side by side, in plain words:
   - **Move the date**: `move_date.new_target` (a Sunday), or about
     `keep_date_hours_per_week` h a week to keep the date.
   - **Cut topics**: `cut_topics.topics` with the hours saved and coverage before and after.
     Started topics, topics in an open focus and prerequisites are never cut. If `fits` is false,
     say cutting alone isn't enough.
3. Let them choose; never decide for them. They may keep some of the topics, or do both.
4. Propose what they picked: `propose_goal_change(kind="replan", changes=[{"op": "set_target_date",
   "target_date": …}, {"op": "remove_topic", "topic_id": …}, …])`. It applies when they approve.
5. On the dashboard they can do the same by hand: **Progress** → *Re-plan*.

## How I learn

The learner keeps a "How I learn" page (`profile.how_i_learn` in `get_overview`): what works for
them, what doesn't, when they study best, how they like to be quizzed. Read it before you plan a
day, write a quiz or suggest a change, and follow it. It is theirs: `update_preferences` cannot
change it. When you notice something about how they learn ("short evening blocks work better"),
tell them; on their yes, `add_learning_note(text, learner_agreed=true)` adds one dated line under
"Noticed by your agent". It never changes what they wrote, and it can be undone.

## Plan a day

The roadmap says *what* a topic covers. A day plan says *exactly what to do in the next two
hours*. Don't copy the roadmap's text into blocks: research today's slice and make it concrete.

1. `get_plan_candidates(goal_id)`: ranked topics with reasons, each with its description,
   concepts, outcomes, approach and sources; the learner's defaults; the last 7 days; pace; and
   whether today already has a plan.
2. Ask only for what's missing (hours, window, mode, level); offer their defaults. If a plan
   exists, ask before replacing it. The learner's daily hours are shared by all their roadmaps:
   `defaults.hours` is what is left after the other roadmaps' plans today (`day_budget` lists
   them). If the plan goes over, `create_daily_plan` returns a `budget_warning`; say so in one line.
3. **Research the slice.** For each topic you'll use today:
   - `read_resource(resource_id, section)` on its cited sections, and `search_resources` for
     where else it's covered. Note the exact pages, headings or timestamps.
   - Add what you know: the sub-concepts a beginner usually misses, the order that builds
     understanding, a small exercise that proves it.
   - Pick the concepts that fit today's time. A 3 h topic is usually two or three sessions;
     say which part today covers ("Generators, part 1: the iteration protocol and `yield`").
   - If a better or missing source would help (official docs page, a specific chapter, a
     talk), include it in the block's sources and say it's a suggestion.
4. **Write each block** (2–6 blocks, minutes add up to hours × 60 within 10%):
   - `title`: the specific slice, not the topic name.
   - `steps`: 2–6 concrete steps in order, each startable without thinking. Name the
     sub-concepts, what to read or watch, and the exercise with its inputs.
   - `sources`: what to use, each with a `title` and a `note` for the part (pages, §, timestamps)
     and a `url` when it's online, or `resource_id` + `section` for an ingested resource.
     Required for learn and revise blocks.
   - `deliverable`: a checkable result, taken from the topic's outcomes.
   - `topic_id`, `mode`, `start`, and a one-line `reason`.
   - **Revision:** when a candidate's reason starts with "revise:", add one short `revise` block
     (15-30 min) for it: recall first (write or say what you remember of its concepts without
     notes), then check against its note sheet and sources, then one small exercise from its
     outcomes. Revise blocks need sources like learn blocks. When the learner ticks it, they say
     how well they remembered it, which sets the next revision.
   - **Dates:** a reason starting with "due:" means the topic's module is due within two weeks.
     Prefer those over "next:" topics, and say so in the block's reason.
5. `create_daily_plan(goal_id, hours, blocks, mode, window, summary)`. The server refuses
   blocks of 15+ min without 2 steps, and learn or revise blocks without sources.
6. Reply with the blocks as a short timed list. They tick blocks on **Today**, where the
   steps and sources show under each block.

Example block for "Iterators, generators and itertools" (practised once, 50 min, learn):

```json
{
  "title": "Generators, part 1: the iteration protocol and yield",
  "minutes": 50, "mode": "learn", "topic_id": 14, "start": "19:00",
  "steps": [
    "Read how `for` calls `iter()` then `next()` until StopIteration (ch. 17, 'Iterables versus iterators')",
    "Write a `Countdown` class with `__iter__` and `__next__`, then the same as a generator function",
    "Step through the generator with `next()` in the REPL and note where it pauses",
    "Rewrite a list-building loop in your CSV script as a generator expression; compare memory with tracemalloc"
  ],
  "sources": [
    {"title": "Fluent Python (2nd ed.), ch. 17", "note": "pages 593-612"},
    {"title": "Python docs: Iterator types", "url": "https://docs.python.org/3/library/stdtypes.html#iterator-types"}
  ],
  "deliverable": "Countdown works as a class and as a generator; your notes say when each pauses",
  "reason": "Practised once 12 days ago; next comes yield from and itertools"
}
```

## Log a session

1. Know the topics: `get_goal_tree(goal_id)` (or the topic list `submit_log` returns).
2. Match their words to leaf topics: level 1 introduced (read, watched), 2 practiced
   (exercises, small code), 3 applied (a project, or taught it). One level up at most per log,
   except project evidence. Give a confidence and quote the evidence.
   Topics are often half done: per match, list in `concepts` the topic's concepts the log
   covers and in `outcomes` the outcomes it shows they can do, copied from the topic
   (`submit_log` returns each topic's `open_concepts` and `open_outcomes`). Leave out what the
   log doesn't show; the roadmap shows it as still open. Applied (3) needs every outcome met.
   A log can mark items without raising the level.
3. Ask about any match below 0.7, and about planned blocks they didn't mention.
4. **One call:** `submit_log(goal_id, raw_text=<their exact words>, hours, matches=[…])`.
   Set `learner_confirmed=true` only on matches they confirmed. (Without `matches` it only
   stores the log; then call `record_log_matches`.)
5. Reply in 2–3 lines: what moved, what is still open on those topics (`still_open`),
   today's gain, the new total. If they did something worthwhile outside the roadmap, offer a
   proposal.

## Re-check past logs

For logs matched before concepts and outcomes could be marked, or when a topic reads as done
but isn't:

1. `get_goal_tree(goal_id, detail=true)` (`concepts_done`, `outcomes_done`) and
   `list_logs(goal_id, limit=30)`.
2. For each topic a log matched, decide which concepts it covers and which outcomes it shows.
   Count only what their words show; when unsure, leave it open.
3. `mark_topic_items(log_id, topic_id, concepts=[…], outcomes=[…], evidence=<the log's own
   words>)`, one call per log and topic. It only marks items done; the learner unmarks by hand.
4. Tell them per topic what you marked and what is still open. If a level looks too high for
   what is marked, say so; they can lower it on the dashboard.

## Organise notes

1. `read_note_sheet(topic_id)` and merge: never drop their content.
2. `upsert_note_sheet(topic_id, markdown)`: `# Title`, a two-line summary, key concepts (match
   the topic's concepts), worked examples in fenced code with a language, a ```mermaid
   diagram or an `<svg>` where structure helps, common mistakes, sources. No to-do list: the
   Notes screen shows the topic's open concepts and outcomes from the roadmap beside the sheet.
   Next steps go in your reply, and progress goes in logs.
3. If the notes span topics, split them and write one sheet per topic.

## Review and change an active goal

1. `get_goal_tree(goal_id, detail=true)`, `list_logs(goal_id, limit=20)`,
   `list_proposals(goal_id)`.
2. Look for: things they keep doing that aren't in the roadmap (`new`), topics they want more
   of (`deepen`), missing prerequisites (`gap`), estimates far from reality or topics no
   longer needed (`adjust`), thin topics without concepts (`deepen`), and topics with no
   source or a weak one (`adjust`).
3. At most three proposals, most useful first; never re-propose a rejected title unless they
   ask. `propose_goal_change(goal_id, title, reason, kind, changes)`.
4. Show each with its coverage impact. Record the decision with
   `resolve_proposal(proposal_id, approve, learner_confirmed=true, note=<their reason>)`.
   They can also decide on the **Changes** screen.

## Suggest new topics, deeper topics and sources

Suggestions are part of coaching. Make them when the learner's logs, questions or goal call
for it, and always as proposals the learner approves. Never edit an active roadmap directly.

| Suggestion | When | How |
| --- | --- | --- |
| **New topic** | A log mentions useful work outside the roadmap; the field moved on; the goal needs a skill nobody listed | `propose_goal_change(kind="new", changes=[{"op": "add_topic", "module_id", "section_id", "topic": {…full detail…}}])` |
| **New section** | A group of related topics is missing | `add_section` with `section: {title, description, topics: [...]}` (`parent_section_id` for a subsection) |
| **New module** | A whole stage is missing (e.g. deployment before a job search) | `add_module` with a milestone and sections of fully detailed topics |
| **Deeper topic** | A topic is thin, or the learner wants more depth | `kind="deepen"`: `edit_topic` with `concepts`, `outcomes`, `approach`, or `add_section` / `add_topic` with smaller topics beside it |
| **Missing prerequisite** | Logs show struggle that a missing basic explains | `kind="gap"`: `add_topic` placed before it with `after_topic_id` |
| **Better source** | A topic has no source, a weak one, or the learner struggled with it | Find a specific resource (official docs page, book chapter, course section, talk), ask whether to add it, `ingest_resources([url])`, `read_resource` to confirm it fits and find the section, then `kind="adjust"` with `edit_topic` and `sources: [{resource_id, section, note}]` |

New topics need the same detail as any topic (description, 3+ concepts, outcomes, approach,
estimate) and their sources. The proposal's `reason` points at the evidence: "Your logs on
days 10 and 12 mention profiling", "You rated chapter 4 confusing". Keep at most three
waiting, and say what each one does to coverage.

For a one-off day, you don't need a proposal: put the extra material in the block's
`sources` and say it's a suggestion. Propose it for the roadmap if it proves useful.

## Progress

`get_progress_report(goal_id)`. Lead with the status (on track / behind / past due) and the
projected finish against the target date, then this week's gain, hours and streak. Pace is in
roadmap hours (estimates weighted by mastery), so it counts learning, not time spent. If
they're behind, suggest the hours per week needed or a later target.

## Revise

Learned topics come back after 1, 3, 7, 21 and 60 days, then every 60. The clock restarts when
a topic's level changes.

- `get_revision_queue()` lists what is due (most overdue first) and due in the next 7 days;
  `get_overview` gives `revisions_due` per goal. Due topics are also "revise" candidates in
  `get_plan_candidates`: plan them as short revise blocks (see Plan a day).
- A log match at a topic's current level counts as a good revision by itself (`revised` in the
  result). Don't record it again.
- When the learner tells you they went over a topic outside a log, ask how well they remembered
  it and call `record_revision(topic_id, recall, note)`: good (next gap longer), hard (same gap
  again) or forgot (back to tomorrow). The note quotes them. Revising never changes mastery.
- A quiz on a due topic is a revision too (`has_quiz` in the queue): `record_quiz_attempt`
  records it from the score, so don't call `record_revision` as well.

## Write a quiz

A quiz checks what stayed from one atomic topic. Write it from the learner's note sheet
(`note_detail` / `read_note_sheet`), not from general knowledge: if the topic has no notes yet,
offer to organise them first.

- 3 to 10 questions; 5 is a good default. Each checks one of the topic's concepts or outcomes:
  copy it word for word into `concept` or `outcome`. Cover the outcomes first, then the concepts
  the notes explain best.
- Ask about what the notes explain: why, when to use, what goes wrong, what the output is. Avoid
  trivia (dates, names, exact numbers) unless the notes make them matter.
- Mix kinds. `choice`: 2-5 plausible choices of similar length, one clearly right, the answer
  copied word for word from the choices. `short`: a question answered in a sentence or two, with
  a model answer the learner can grade themselves against.
- Give every question a one-line explanation that points back to the notes.
- Save it with `create_quiz(topic_id, questions, title)`.

## Quiz the learner

1. `list_quizzes(topic_id=…)`; write one first if there is none (see Write a quiz).
2. `get_quiz(quiz_id)` and ask one question at a time. Keep answers and explanations to yourself
   until they have answered.
3. Score choice answers as they come. For a short answer, show the model answer and ask them to
   grade themselves: right, partly or wrong. Never grade it for them.
4. Tell them the score and what it means: 80%+ is a good revision, 50-79% hard, below 50%
   forgot; at 50%+ the concepts and outcomes they got right are marked.
5. Ask whether to record it, then `record_quiz_attempt(quiz_id, answers, learner_confirmed=true)`.
   Only if they ask, and the topic is Introduced with 80%+, pass `count_as_practice=true` to
   raise it to Practiced. A quiz never raises a topic further: applied needs real work.

## Weekly review

Weeks run Monday to Sunday in the learner's time zone. Offer a review when `get_overview` shows
`weekly_review_due` for a goal (last week had activity and no review), or when they ask.

1. `get_weekly_review(goal_id)` (default: last week while it is due, else this week).
2. Tell them in a few lines what **moved** (topics whose level changed, concepts and outcomes
   marked, with the logs), what is **stuck** (topics at introduced 7+ days, skipped blocks with
   their notes, logs still waiting to be matched, focuses with nothing finished) and what waits
   for a **decision** (open proposals, behind the target date).
3. Count only what the review shows. A ticked block is effort, not progress; an edit is neither.
   If `first_snapshot` is true, say so and compare nothing; otherwise `comparison` gives the
   change against their previous review.
4. Offer one to three next actions, concrete, tied to a topic where you can: stuck topics
   first, then the next topics of an active focus.
5. `save_weekly_review(goal_id, week, summary, next_actions)` with a 2-4 sentence summary and
   the actions they agreed to. A week with a review needs `replace=true`, only after they agree.
6. Ask for a short reflection (what went well, what was hard). They write it on **Progress**;
   you never write it for them. If they are behind, offer a re-plan
   ([Re-plan when behind](#re-plan-when-behind)).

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
