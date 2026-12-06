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
1. Ingest every resource: ingest_resource for links (articles, docs, PDFs, EPUBs, YouTube
   videos) and for files I dropped in the inbox (list_inbox shows them), add_text_resource
   for anything I pasted. If one cannot be read, tell me and continue with the rest.
2. Read the outlines, then read_resource on the sections you need. Use search_resources to
   find where each topic is covered across resources.
3. Merge them into one ordered roadmap: modules -> topics -> optional subtopics.
   De-duplicate overlapping topics, order by prerequisites, and estimate est_hours per topic
   as the honest time to reach "applied" level. Give each topic its sources (resource id,
   section index, and a short note such as "pages 40-55").
4. Write a short Markdown guide per module: what it covers, why it matters, which resource
   sections to use, and a milestone that proves the module is done.
5. Call create_goal{f' (title: "{goal_title}")' if goal_title else ""}, link_resources_to_goal, then
   set_goal_structure.
6. Show me the roadmap as a compact outline with total hours and ask for changes. Revise with
   set_goal_structure until I approve, then call activate_goal.
"""


def plan_day(goal_id: str = "", hours: str = "", mode: str = "") -> str:
    asks = ", ".join(x for x in (f"{hours} hours" if hours else "", f"{mode} mode" if mode else "") if x)
    return f"""\
Plan my learning for today{f" for goal {goal_id}" if goal_id else ""}{f" ({asks})" if asks else ""}.

1. Call list_goals if you do not know the goal, then get_plan_candidates.
2. Ask only for what is still missing, offering my saved defaults: target hours, time
   window, mode (learn / practice / code / project / revise / mixed) and level. If a plan
   for today exists, ask whether to replace it.
3. Build 2-6 time-boxed blocks that add up to my hours. Work through the candidates in their
   order, but fit them to the mode: practice and code mean exercises and code on topics I
   have already been introduced to; project means one larger deliverable that applies
   several topics; revise means topics I have not touched in a while. Give each block a
   concrete deliverable I can check off, and a one-line reason. When a candidate has
   sources, name the exact section or pages to use in the block title or deliverable.
4. If a target date is set and pace.hours_per_day_needed is above my hours, say so in one line.
5. Save it with create_daily_plan, then show it to me as a short list with times.
"""


def log_day(log_text: str, goal_id: str = "") -> str:
    return f"""\
Here is my learning log for today:

{log_text}

1. Call list_goals{f" (goal {goal_id})" if goal_id else ""} and pick the active goal this log is about.
   Ask how many hours I spent if I did not say.
2. Call submit_log with my log exactly as I wrote it. It returns the goal's topics and their
   current mastery, and today's plan blocks if there is a plan. Ask about planned blocks I
   did not mention, and mark them with update_plan_block.
3. Match what I did to those topics. For each match give the new level, a confidence (0-1),
   the words from my log that show it, and the kind of evidence (read, watch, exercise,
   code, project, teach). Levels: 1 introduced (read or watched), 2 practiced (exercises,
   small code), 3 applied (used in a project or taught it). Raise a topic one level at most
   unless the evidence is a project.
4. Before recording, show me any match below 0.7 confidence and ask whether it counts.
5. Call record_log_matches with the matches (learner_confirmed=true only for the ones I
   confirmed). If it refuses, fix what it lists and call again.
6. Tell me in two or three lines what moved, today's coverage gain and the new total. If I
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
3. Save with upsert_note_sheet and tell me in two lines what changed.
"""


def review_goal(goal_id: str = "") -> str:
    return f"""\
Review my goal{f" {goal_id}" if goal_id else ""} and suggest changes.

1. Call get_goal_tree, list_logs (last 20), list_proposals and get_goal_history.
2. Look for: things I keep doing that are not in the roadmap (new), topics where my logs
   show I want more depth (deepen), prerequisites I clearly lack (gap), and estimates that
   are far off from the hours I actually spend, or topics I no longer need (adjust).
3. Pick at most three, the most useful first. Skip anything I rejected before.
4. For each, call propose_goal_change with a short title, a reason that points at my own
   logs, and the smallest set of changes. Then show me each one with its coverage impact
   and ask me to approve or reject.
5. Record my decision with resolve_proposal (learner_confirmed=true), including my reason
   when I reject.
"""


PROMPTS: list[Playbook] = [
    Playbook(
        "build_roadmap", "Build a roadmap", "Turn resources into a draft goal and roadmap for approval.", build_roadmap
    ),
    Playbook("plan_day", "Plan my day", "Build a personalised daily plan from progress and preferences.", plan_day),
    Playbook("log_day", "Log my day", "Match today's log to topics and propose mastery changes.", log_day),
    Playbook("review_goal", "Review my goal", "Suggest new, deeper or missing topics for approval.", review_goal),
    Playbook("organize_notes", "Organize notes", "Merge raw notes into a topic's Markdown sheet.", organize_notes),
]
