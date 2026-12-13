"""Playbooks exposed as MCP prompts, so every client gets the same workflows."""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Playbook:
    name: str
    title: str
    description: str
    render: Callable[..., str]


def build_roadmap(resources: str, goal_title: str = "") -> str:
    return f"""\
Build a learning goal from these resources:

{resources}

Steps:
1. Read them in one call: ingest_resources with the links and "inbox:*" for files I dropped
   in the inbox; add_text_resource for anything I pasted. Tell me about any that failed.
2. Read the outlines, then read_resource on the sections that set the scope. Use
   search_resources to find where each topic is covered. If a resource is a guideline that
   only points elsewhere, cite it and write the content yourself.
3. Ask me (in one message) for what you still need: target date, hours per week, my level.
4. Design the roadmap as JSON: modules (stages, each with a description and a milestone I
   build or do) -> sections (a group such as "Learn OOP", with an optional description) ->
   optional subsections, one level -> atomic topics of 30 min-2 h, so one topic fits one day.
   Split anything bigger into several topics. For every topic write:
   a description (what and why), 3-10 concepts to understand, 1-4 checkable outcomes, and an
   approach (the order, which section to read, the exercises). Estimate est_hours honestly
   for my level, and cite sources (resource id, section index, a note such as "pages 40-55").
5. Save it in one call: draft_roadmap{f' (title: "{goal_title}")' if goal_title else ""} with the
   modules and resource_ids. If it returns gaps, fix them and call again with goal_id.
6. Show me the outline it returns, with the total hours and whether it fits my weekly time.
   Revise with draft_roadmap(goal_id=...) until I approve, then call activate_goal.
"""


def roadmap_from_video(video_url: str, goal_title: str = "") -> str:
    return f"""\
Build a learning roadmap from this YouTube video: {video_url}

1. Read it: ingest_resources with the link. If it fails, tell me why and stop. (A playlist
   is not one video: ask me for the video links.)
2. read_resource section 0, "About this video": title, channel, length, chapters, description
   and what the transcript is. Tell me in one line. With no transcript, build from the
   chapters, the description and your own knowledge of the subject, and say so. With
   automatic or translated captions, spell misheard names and terms correctly.
3. Read the whole transcript: read_resource on every section, following next_chunk until it is
   empty. Each section's ref is its time range; [m:ss] markers are about a minute apart. Note
   what is taught at which time, the demos and exercises, what the video assumes I know and
   what it leaves out.
4. Ask me (in one message) for what you still need: target date, hours per week, my level,
   and whether I want to follow along or master it.
5. Design the roadmap as JSON: modules (stages, each with a description and a milestone I
   build) -> sections (usually the chapters; split long ones where the subject changes) ->
   atomic topics of 30 min-2 h named for what is learned. Skip intros, outros and sponsor
   segments; add practice and any prerequisites the video assumes. For every topic write a
   description, 3-10 concepts, 1-4 checkable outcomes and an approach that starts with the
   exact stretch to watch and a link to it (https://youtu.be/<id>?t=<seconds>), then what to
   do. Cite the source as the resource id, the chapter's section index and a note with the
   time range ("14:40-22:05"). est_hours is watching time x 2-3 for my level, at most 2 h.
6. Save it: draft_roadmap{f' (title: "{goal_title}")' if goal_title else " (title from the video)"} with
   the modules and resource_ids. If it returns gaps, fix them and call again with goal_id.
7. Show me the outline with the total hours next to the video's length and whether it fits my
   week. Revise with draft_roadmap(goal_id=...) until I approve, then call activate_goal, and
   offer a first focus.
"""


def plan_day(goal_id: str = "", hours: str = "", mode: str = "") -> str:
    asks = ", ".join(x for x in (f"{hours} hours" if hours else "", f"{mode} mode" if mode else "") if x)
    return f"""\
Plan my learning for today{f" for goal {goal_id}" if goal_id else ""}{f" ({asks})" if asks else ""}.

1. Call get_overview if you do not know the goal, then get_plan_candidates. Each candidate
   has its concepts, outcomes, approach and sources. Follow my How I learn page
   (profile.how_i_learn in get_overview): block length, time of day, kinds of practice.
2. Ask only for what is still missing, offering my saved defaults: target hours, time
   window, mode (learn / practice / code / project / revise / mixed) and level. If a plan
   for today exists, ask whether to replace it.
3. Research today's slice; the roadmap text is a starting point, not the plan. Read the
   candidate's sources (read_resource on the cited sections, search_resources for more) and use
   what you know about the subject. Decide which concepts fit in today's time and in what order.
4. Build 2-6 time-boxed blocks that add up to my hours. Fit them to the mode: practice and code
   mean exercises on topics I have been introduced to; project means one larger deliverable;
   revise means topics due for revision (candidates whose reason starts with "revise:"): recall
   first, then check against the note and sources. Whatever the mode, add one short revise block
   (15-30 min) for a topic that is due. Candidates whose reason starts with "due:" are in a
   module due within two weeks: prefer them over "next:" topics. For every block give:
   - steps: 2-6 concrete steps in order (the sub-concepts to cover, what to read or watch, the
     exact exercise with its inputs), specific enough that I can start without thinking;
   - sources: chapter and pages, video timestamps, a docs page URL, or an ingested resource and
     section. Suggest good material beyond the roadmap when it helps, and say so;
   - a deliverable I can check off (from the topic's outcomes) and a one-line reason.
5. If a target date is set and pace.hours_per_day_needed is above my hours, say so in one line,
   and if get_overview shows replan_offer for the goal, offer a re-plan (get_replan_options).
   My daily hours are shared by all my roadmaps: defaults.hours is what other roadmaps' plans
   leave of today (day_budget). If create_daily_plan returns a budget_warning, tell me.
6. Save it with create_daily_plan, then show it to me as a short list with times. If you found
   a resource or topic worth adding to the roadmap itself, offer it as a proposal.
"""


def log_day(log_text: str, goal_id: str = "") -> str:
    return f"""\
Here is my learning log for today:

{log_text}

1. Call get_overview{f" (goal {goal_id})" if goal_id else ""} and pick the active goal this log is about,
   then get_goal_tree for its topics. Ask how many hours I spent if I did not say. If today
   has a plan, ask about planned blocks I did not mention and mark them with update_plan_block.
2. Keep my log exactly as I wrote it.
3. Match what I did to those topics. For each match give the new level, a confidence (0-1),
   the words from my log that show it, and the kind of evidence (read, watch, exercise,
   code, project, teach). Levels: 1 introduced (read or watched), 2 practiced (exercises,
   small code), 3 applied (used in a project or taught it). Raise a topic one level at most
   unless the evidence is a project. Also list the topic's concepts my log covers (concepts)
   and the outcomes it shows I can do (outcomes), copied from the topic; leave out the rest,
   so the roadmap shows them as still open. Applied needs every outcome met.
4. Before recording, show me any match below 0.7 confidence and ask whether it counts.
5. Call submit_log with my words, the hours and the matches in one call (learner_confirmed=true
   only for the ones I confirmed). If it refuses, fix what it lists and call again.
6. Tell me in two or three lines what moved, what is still open on those topics (still_open),
   today's coverage gain and the new total. If I
   did something worthwhile that is not in the goal, offer to propose adding it
   (propose_goal_change, source "log <id>").
"""


def organize_notes(topic_id: str, raw_notes: str) -> str:
    return f"""\
Organize these raw notes into the note sheet for topic {topic_id}:

{raw_notes}

1. Read the existing sheet with read_note_sheet and merge; never drop my content. If the
   notes cover several topics, split them and write one sheet per topic (get_goal_tree has
   the ids); search_notes shows where related material already lives.
2. Structure each sheet:
   - "# <topic title>", then a two-line summary
   - key concepts, in my words where I had good ones
   - worked examples: fenced code blocks with a language tag, short and runnable
   - a diagram where structure helps: a ```mermaid block for flows and sequences, or a raw
     <svg> (viewBox, a <title>, readable text, no scripts) for drawn layouts
   - math as $...$ or $$...$$ when it helps
   - common mistakes, then sources (resource sections from list_resources, links)
   - no to-do list: the dashboard shows the topic's open concepts and outcomes beside the sheet
3. Save with upsert_note_sheet and tell me in two lines what changed.
"""


def recheck_logs(goal_id: str = "") -> str:
    return f"""\
Re-check my past logs{f" for goal {goal_id}" if goal_id else ""} and mark what I actually covered.

1. Call get_goal_tree with detail=true and list_logs (last 30). concepts_done and outcomes_done
   show what is marked already.
2. For each topic a log matched, read the log and decide which of the topic's concepts it
   covers and which outcomes it shows I can do. Count only what my words show; when unsure,
   leave it open.
3. Call mark_topic_items once per log and topic, with evidence quoting my log word for word.
4. Tell me in a few lines, per topic, what you marked and what is still open. If a topic's
   level looks too high for what is marked, say so; I can lower it myself on the dashboard.
"""


def review_goal(goal_id: str = "") -> str:
    return f"""\
Review my goal{f" {goal_id}" if goal_id else ""} and suggest changes.

1. Call get_goal_tree with detail=true, list_logs (last 20), list_proposals and get_goal_history.
2. Look for: things I keep doing that are not in the roadmap (new), topics where my logs
   show I want more depth (deepen), prerequisites I clearly lack (gap), and estimates that
   are far off from the hours I actually spend, or topics I no longer need (adjust). Topics
   without concepts, outcomes or an approach are thin: propose to deepen them (edit_topic with
   concepts, outcomes, approach, or a section of smaller topics with add_section).
3. Pick at most three, the most useful first. Skip anything I rejected before.
4. For each, call propose_goal_change with a short title, a reason that points at my own
   logs, and the smallest set of changes. Then show me each one with its coverage impact
   and ask me to approve or reject.
5. Record my decision with resolve_proposal (learner_confirmed=true), including my reason
   when I reject.
"""


def weekly_review(goal_id: str = "", week: str = "") -> str:
    return f"""\
Do my weekly review{f" for goal {goal_id}" if goal_id else ""}{f" for the week of {week}" if week else ""}.

1. Call get_weekly_review (goal_id{", week" if week else ""}). With several active goals and
   none named, review each one whose weekly_review_due is true in get_overview.
2. Tell me in a few lines: what moved (topics, levels, what I marked), what is stuck (topics at
   introduced, skipped blocks and my notes on them, logs still waiting to be matched), and any
   decision waiting (open proposals, falling behind the target date). Count only what the review
   shows: a ticked block or an edit is not progress. If first_snapshot is true, say it is the
   first review and compare nothing; otherwise use comparison for "more or less than last week".
3. Offer one to three next actions for the coming week, concrete and tied to a topic where you
   can (stuck topics first, then the next topics of an active focus). Ask me for changes.
4. Call save_weekly_review with a 2-4 sentence summary and the actions I agreed to. If the week
   already has a review, show it and replace it (replace=true) only if I agree.
5. Ask me for a short reflection (what went well, what was hard); I write it on the Progress
   screen. If I am behind the target date, offer a re-plan as a proposal; don't change the goal.
"""


def quiz_me(topic: str = "") -> str:
    return f"""\
Quiz me{f" on {topic}" if topic else " on a topic that is due for revision"}.

1. Find the topic{"" if topic else ": get_revision_queue, the most overdue due topic (prefer one with has_quiz)"}.
   list_quizzes(topic_id=...) shows its quizzes and my past scores.
2. If it has none, read its notes (note_detail) and write one with create_quiz: 3-10 questions
   from my notes, each tied to one of the topic's concepts or outcomes, mixing choice and short.
   If the topic has no notes, tell me and offer to organise them first.
3. get_quiz and ask me one question at a time. Don't show answers until I have answered. For a
   short answer, show the model answer and let me grade myself: right, partly or wrong.
4. Tell me my score and which concepts or outcomes held. Ask whether to record it; on yes, call
   record_quiz_attempt with learner_confirmed=true. Only if I ask, and the topic is introduced
   with 80% or more, pass count_as_practice=true.
"""


PROMPTS: list[Playbook] = [
    Playbook(
        "build_roadmap", "Build a roadmap", "Turn resources into a draft goal and roadmap for approval.", build_roadmap
    ),
    Playbook(
        "roadmap_from_video",
        "Roadmap from a YouTube video",
        "Read a YouTube video's chapters and transcript and turn it into a draft roadmap.",
        roadmap_from_video,
    ),
    Playbook("plan_day", "Plan my day", "Build a personalised daily plan from progress and preferences.", plan_day),
    Playbook("log_day", "Log my day", "Match today's log to topics and propose mastery changes.", log_day),
    Playbook("recheck_logs", "Re-check my logs", "Mark the concepts and outcomes past logs show.", recheck_logs),
    Playbook("review_goal", "Review my goal", "Suggest new, deeper or missing topics for approval.", review_goal),
    Playbook(
        "weekly_review", "Weekly review", "Review the week: what moved, what is stuck, what comes next.", weekly_review
    ),
    Playbook("quiz_me", "Quiz me", "Test what stayed from a topic with a quiz built on its notes.", quiz_me),
    Playbook("organize_notes", "Organize notes", "Merge raw notes into a topic's Markdown sheet.", organize_notes),
]
