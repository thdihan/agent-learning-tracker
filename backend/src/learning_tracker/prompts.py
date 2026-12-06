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
1. Read every resource (Phase 0: use the text the learner pasted or your own fetch tools).
2. Merge them into one ordered roadmap: modules -> topics -> optional subtopics.
   De-duplicate overlapping topics, order by prerequisites, estimate est_hours per topic
   as the honest time to reach "applied" level.
3. Write a short Markdown guide per module: what it covers, why it matters, which resource
   sections to use, and a milestone that proves the module is done.
4. Call create_goal{f' (title: "{goal_title}")' if goal_title else ""}, then set_goal_structure.
5. Show the learner the roadmap as a compact outline with total hours and ask for changes.
   Revise with set_goal_structure until they approve, then call activate_goal.
"""


def plan_day(goal_id: str = "") -> str:
    return f"""\
Plan today's learning{f" for goal {goal_id}" if goal_id else ""}.

1. Call get_learner_profile and get_progress_snapshot.
2. Ask only for what is missing, offering saved preferences as defaults: target hours,
   time window, mode (learn / practice / code / project / revise / mixed) and level.
3. Pick topics in this order: unfinished prerequisites, weak topics, then the next
   unstarted roadmap topics. Give each block a concrete deliverable.
4. Phase 0 has no plan tool yet: present the plan in chat as time-boxed blocks.
"""


def log_day(log_text: str) -> str:
    return f"""\
Here is my learning log for today:

{log_text}

1. Map each thing I did to topics from get_goal_tree, with a confidence score.
2. Ask me about any match below 0.7 confidence before counting it.
3. Mastery levels: 1 introduced (read/watched), 2 practiced (exercises, small code),
   3 applied (used in a project or taught it). Move at most one level per log unless
   the evidence is a project.
4. Phase 0 has no log tool yet: report the matches and proposed levels in chat.
"""


def organize_notes(topic_id: str, raw_notes: str) -> str:
    return f"""\
Organize these raw notes into the note sheet for topic {topic_id}:

{raw_notes}

1. Read the existing sheet with read_note_sheet and merge; never drop my content.
2. Structure: a two-line summary, key concepts, worked examples or code, a diagram
   (inline SVG or a mermaid block) where structure helps, common mistakes, and sources.
3. Save with upsert_note_sheet and tell me what changed.
"""


PROMPTS: list[Playbook] = [
    Playbook(
        "build_roadmap", "Build a roadmap", "Turn resources into a draft goal and roadmap for approval.", build_roadmap
    ),
    Playbook("plan_day", "Plan my day", "Build a personalised daily plan from progress and preferences.", plan_day),
    Playbook("log_day", "Log my day", "Match today's log to topics and propose mastery changes.", log_day),
    Playbook("organize_notes", "Organize notes", "Merge raw notes into a topic's Markdown sheet.", organize_notes),
]
