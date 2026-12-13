# Your first day: a guided tour

This guide takes you from a fresh install to a full learning loop: a roadmap you approved, a
plan for today, a logged session, organised notes and a progress report. It takes about
20 minutes. The screenshots follow one learner who wants to learn Docker and Kubernetes.

**How the tracker works, in one line:** you talk to your AI agent as usual; the agent changes
your goals, plans, logs and notes through the tracker's MCP tools; the dashboard shows the
result live. You never fill in forms. The only things you click are your own decisions:
ticking off plan blocks and approving roadmap changes.

What you'll do:

1. [Start the tracker](#1-start-the-tracker)
2. [Connect your agent](#2-connect-your-agent)
3. [Tell it about yourself](#3-tell-it-about-yourself)
4. [Give it your resources](#4-give-it-your-resources)
5. [Review and approve your roadmap](#5-review-and-approve-your-roadmap)
6. [Plan today](#6-plan-today)
7. [Study, then log what you did](#7-study-then-log-what-you-did)
8. [Organise your notes](#8-organise-your-notes)
9. [Decide on suggested changes](#9-decide-on-suggested-changes)
10. [Check your progress](#10-check-your-progress)
11. [Undo a mistake](#11-undo-a-mistake)
12. [Your daily routine](#12-your-daily-routine)

---

## 1. Start the tracker

You need Docker and git. In a terminal:

```bash
git clone https://github.com/thdihan/agent-learning-tracker.git
```

```bash
cd agent-learning-tracker
```

```bash
cp .env.example .env
```

On Linux, set `PUID` and `PGID` in `.env` to the output of `id -u` and `id -g`, so the files
in `./data` belong to you. Then start it:

```bash
docker compose up -d --build
```

Open **<http://localhost:8765>** and **create your account** (name, email, password). The
first account is the owner of this tracker; anyone else who signs up later gets their own
separate tracker. The dashboard then opens on **Now**. With no goal yet, it shows
the first message to send your agent, written out for you.

![The Now screen on first run, with no goal yet](images/tour/01-empty.png)

The green **Live** dot at the bottom left means the dashboard is connected and will update
by itself whenever your agent changes something. You can leave this tab open all day.

**Want to look around first?** Add demo goals with three weeks of history:

```bash
docker exec -u 1000:1000 learning-tracker learning-tracker demo
```

Delete them from the bottom of the Roadmap screen when you're done (see
[Delete a goal](#delete-a-goal)).

## 2. Connect your agent

Add the tracker as an MCP server in the agent client you use. The endpoint is
`http://localhost:8765/mcp`, and your agent needs a token for it: in the dashboard, open
**Settings → Agent tokens**, name it (say, *Claude Code on my laptop*) and select **Create
token**. Copy it now; it is shown only once. The agent then sees and changes only your data.

**Claude Code** (put your token in place of `<token>`):

```bash
claude mcp add --transport http --scope user learning-tracker http://localhost:8765/mcp --header "Authorization: Bearer <token>"
```

If you connected your agent before accounts existed, remove it (`claude mcp remove learning-tracker
--scope user`) and add it again with the token: without one the tracker answers 401 and the agent
reports that it cannot connect or needs authentication.

**Claude Desktop, Antigravity, or another client:** see
[Connect your agent](../README.md#connect-your-agent) in the README for the config to paste.

Then install the **agent skill**, which teaches your agent the whole routine in this guide
and how to build detailed roadmaps. In Claude Code:

```bash
cp -r skills/learning-tracker ~/.claude/skills/
```

For Claude Desktop or claude.ai, download **<http://localhost:8765/api/skill.zip>** and add
it in the app's skills settings. Other clients: see
[Install the agent skill](../README.md#install-the-agent-skill-recommended).

Test it by asking your agent:

> Show me my learning goals.

It should say you have none yet. If it says it has no such tool, see
[Troubleshooting](#troubleshooting).

**About prompts (playbooks).** The tracker ships seven playbooks that tell the agent exactly
how to do the common jobs: `build_roadmap`, `roadmap_from_video`, `plan_day`, `log_day`, `recheck_logs`, `organize_notes` and
`review_goal`. In Claude Code they appear as slash commands, such as
`/mcp__learning-tracker__plan_day`. Other clients show them in their prompt or attachment
menu. You don't have to use them: asking in your own words works too, and this guide shows
both.

## 3. Tell it about yourself

Give the agent a few facts once, and it uses them as defaults from then on:

> My time zone is Asia/Dhaka. I usually study 2 hours on weekday evenings, 19:00 to 21:00.
> I'm a beginner with containers.

The time zone matters most: it decides what "today" means for your plans and logs. You can
change any of this later with another sentence ("I have 3 hours on Saturdays now").

**Or set it yourself:** open **Settings** (bottom of the sidebar; the gear at the top on a
phone). Set your name, hours a day, usual study time, the ways you like to study, your level,
time zone (*Use* fills in this device's zone) and notes for your agent, then **Save settings**.

## 4. Give it your resources

Tell the agent what you're learning from. The tracker reads the resources itself, so each
roadmap topic can point at the exact chapter or pages to study.

| You have | Do this |
| --- | --- |
| A web page, docs page or blog post | Paste the link |
| A PDF or EPUB online | Paste the link |
| A YouTube video | Paste the link (its chapters, description and transcript are used) |
| A PDF, EPUB, Markdown, text or HTML file on your computer | Drop it in `data/inbox/` |
| A syllabus or course outline | Paste the text into the chat |

**A roadmap from one video.** Paste a YouTube link and ask, or use the `roadmap_from_video`
playbook:

> Make me a roadmap from this video: https://www.youtube.com/watch?v=… I have 5 hours a week.

The tracker reads the video's title, chapters, description and captions (English first;
otherwise another language, machine-translated). The agent reads the whole transcript and
turns it into modules, sections and atomic topics. Each topic says exactly which stretch to
watch (*Watch 14:40–22:05*, with a link that starts there) and what to practise afterwards.
Intros and sponsor segments are left out. A video without captions still works from its
chapters and description, and the agent tells you so.

Then ask for a roadmap, with the `build_roadmap` playbook or in your own words:

> I want to learn Docker and Kubernetes by the end of February, about 8 hours a week. Ingest
> the files in my inbox and use the official Docker getting-started guide. Build me a
> roadmap.

The agent reads the resources, asks anything it needs to know, and creates a **draft** goal:
modules, topics with hour estimates, and the source section for each topic.

**Add resources yourself.** On **Roadmap**, under *Sources*, choose **Add a resource**:
*Link* (a page, PDF or video), *File* (PDF, EPUB, Markdown, text or HTML from your computer,
up to the upload limit), *Paste text* (a syllabus or outline; Markdown headings become sections
you can cite) or *From library* (something you added for another goal). The unlink icon takes
a resource off this goal; it stays in your library.

## 5. Review and approve your roadmap

Look at the **Roadmap** screen. The draft is marked as waiting for your approval, and
nothing counts towards progress yet.

![A draft roadmap with three modules, source sections and a waiting-for-approval banner](images/tour/02-draft-roadmap.png)

The roadmap is drawn like a transit map. Each module is a **line** with its own colour and
number, and each topic is a **station** on it. A station fills in as you learn the topic:
hollow means not started, a dot means introduced, half full means practiced, and solid means
applied. The level is always written next to it too.

Check three things:

- **Order:** do the modules build on each other in an order that makes sense to you?
- **Estimates:** are the hours believable for your level? The total sets your pace.
- **Sources:** each topic shows where to study it, such as *Docker Deep Dive › Images and
  layers · p. 1*. The **Sources** list at the bottom shows everything the agent read.
- **Detail:** click a topic to open it. You'll see what it is, the **concepts to
  understand**, what **you'll be able to do** when done, and **how to proceed**. If the
  agent only pointed at pages, the draft banner lists what's missing. The agent has to fill
  that in before it can activate the roadmap; you can approve without it.
- **Size:** every topic is at most **2 hours**, so a single topic fits one day's plan. A topic
  over that says *Too big for one day*, with a **Split it** button.

Change it in either of two ways:

- **Ask your agent** in plain words ("merge Volumes into Images", "Kubernetes needs more
  time, I've never used it").
- **Edit it yourself.** A draft opens with its edit controls showing; on an active roadmap
  press **Edit roadmap**. You can edit the goal (title, why, target date, hours per week),
  add, edit, reorder and remove modules, sections and topics, and **split** a topic into
  smaller topics. A split shares the topic's hours, concepts and outcomes out across the parts
  for you to adjust, and any progress you made on the topic carries over to every part.

Then press **Approve roadmap** in the draft banner, or tell your agent:

> The roadmap looks good. Approve and activate it.

You can start without an agent too: **New goal** on the Roadmap screen starts an empty draft.

Once it's active, the agent can't edit the roadmap behind your back: every change it wants is
a proposal you approve (see [step 9](#9-decide-on-suggested-changes)). Your own edits apply
at once and each one becomes a new roadmap version. Topics keep their plans, logs and notes
when you rename or move them. Modules can't move a topic to another module yet: remove it and
add it again there.

## 6. Pick a focus, then plan a session

A **focus** is a short-term goal: the part of your roadmap you're working on now, with no
daily deadline. It can be a whole module, a section (*Learn OOP*), a subsection or a few
topics. On **Roadmap**, press **Focus** next to any of them and choose **New focus** or add it
to one you already have. Or ask your agent:

> Make a focus for the OOP section, to finish by Friday.

**Now**, the home screen, shows each open focus: how many topics are done, the hours, an
optional target date, and every topic grouped by section with a tick box. **Next up** marks
the first one you haven't finished. Ticking a topic moves it one level up on your roadmap
straight away (*Not started* → *Introduced* → *Practiced* → *Applied*), so coverage and
Progress update too. The **⋮** menu next to a topic finishes it at a level you choose, or
takes it out of the focus. Untick it, or undo from Changes, and the roadmap goes back.

A log does the same: when your agent matches *"built the Vector class"* to a topic in a
focus and the level reaches the topic's target, its box is ticked for you.

Want another pass at something? Pick it again: a topic you finished comes back as **Round 2**,
aiming one level higher. A topic waits in one open focus at a time. When every topic is done,
**Close focus** files it under *closed focuses*, where you can reopen it.

Your agent may suggest a focus (*"Next after OOP: generators and async"*). It waits below
yours as **Suggested by your agent** until you press **Start this focus** or **Dismiss**.

### Today's session (optional)

A focus says *what*; a day plan says *how, today*, in time-boxed blocks. Ask for a plan, with the `plan_day` playbook or directly:

> Plan my day: 2 hours this evening, mixed learning and practice.

The agent fills in anything you didn't say from your saved preferences, picks topics (skipped
ones first, then ones stuck at *Introduced*, then the next new ones) and splits your time
into blocks, starting with your focus. It appears on **Now**, under your focuses:

![Today's session: a 2-hour plan drawn as a line with three stops. The first is ticked and the next is marked You are here](images/tour/03-today.png)

Each block has a time, a topic, a mode (Learn or Practice) and a **Done when** line that
tells you what finishing looks like. Under it are the block's **steps** (what to cover, read
or build, in order) and the **sources** to use, with pages, timestamps or links. The agent
researches these from the topic's sources, so they go further than the roadmap text. Open
blocks show them; a ticked block folds them away (*Show steps*). The plan runs down a line in
the colours of its modules, and the next open block is marked **You are here** in yellow. As
you work, tick a block by clicking its station on the line (it fills in) or press **Skip**. You can also tell the agent ("I skipped the volumes block").

**No agent at hand?** If a model API is set up (see [Plan with AI](../README.md#plan-with-ai-no-agent-needed) in the
README), Today's session shows **Plan with AI** instead. Pick your hours, mode and an
optional focus, then press the button. The model gets the same instructions and rules as your
agent. It works in the background, so you can keep using the app; the plan appears on Now
by itself in a minute or so, and the button stays disabled until then. **Replan with AI** next to a plan replaces it.

**Plan it yourself.** Every topic fits one day, so you can build a plan topic by topic:

- On **Roadmap**, the calendar icon next to a topic adds it to today. It fills in a block from
  the topic: its hours, a mode from how far you got (Learn, then Practice, then Project), steps
  from its concepts, its sources, and *Done when* from its first outcome. Once a topic is in
  the plan, the icon turns into a check that takes you to Now.
- With no plan yet, Today's session lists the next unfinished topics on your roadmap, each with **Add to
  today**, and offers **Start an empty plan**.
- **Edit plan** on Now lets you change anything: the hours, time window, focus and summary
  (**Edit details**), and every block's title, minutes, mode, start time, topic, *Done when*,
  steps and sources. You can also add, reorder and remove blocks, and add more roadmap
  topics. This works the same on a plan your agent made.

An agent's plan is refused when its blocks don't add up to your hours, or miss steps or
sources. Yours isn't: those show as **Worth a look before you start** while you edit. Each
edit can be undone from Changes.

Ticking a block only tracks the plan. It does **not** change your progress (ticking a topic in a focus does): that comes from your
log, in the next step.

## 7. Study, then log what you did

After your session, tell the agent what you actually did, in your own words. Use the
`log_day` playbook or just say it:

> Log my day: read the images chapter and wrote a Dockerfile for my Flask app, got it under
> 150 MB with a slim base image. Also skimmed volumes. About 2 hours.

The agent saves your words, matches them to roadmap topics with a confidence score, and
**asks you** about any match it isn't sure of (below 0.7 confidence). Answer it, and it
records the matches. Open **Logs**:

![The Logs screen showing a day's log, the topics it moved and a match the learner confirmed](images/tour/04-logs.png)

Each log shows your original words and the topics it moved, from the old level to the new
one. A topic has three levels:

| Level | Counts as | Means |
| --- | --- | --- |
| Introduced | 30% of the topic | You read or watched it |
| Practiced | 65% | You did exercises or wrote small code |
| Applied | 100% | You used it in a project or taught it |

The tracker enforces fair rules, so an over-eager agent can't inflate your progress: one log
raises a topic by one level at most (project work can go straight to Applied), logs never
lower a level, and uncertain matches need your yes.

**Half done is fine.** The agent also notes which of the topic's concepts your log covers and
which outcomes it shows you can do. Open the topic on **Roadmap**: done items carry a tick,
the rest stay open, and the row shows "4 of 6 concepts · 0 of 2 outcomes". A topic reaches
Applied only when every outcome is met. Click any concept or outcome to tick or untick it
yourself. For older logs, ask *"Re-check my past logs"*.

**Log it yourself.** Press **Log a session** on Logs. Write what you did, pick the day and
hours, then add the topics you worked on. Topics from today's plan are one click away. For
each topic, choose where you are now: Not started, Introduced, Practiced or Applied, and
optionally how you learned it. The agent's rules don't apply to you, because you know your
own progress: you can set any level, and lower one too if you've forgotten a topic. These
changes show *set by you* in the log.

If you write only words and pick no topics, the log waits for your agent to match it. A
waiting log has a **Set the levels yourself** button if you'd rather not wait. Undo on Changes
removes a log you made, and its levels with it.

## 8. Organise your notes

Paste your rough notes and ask the agent to turn them into a clean sheet, with the
`organize_notes` playbook or directly:

> Organise these into my sheet for Images and layers: *(paste your notes)*

The agent writes one Markdown sheet per topic, with headings, examples, tables, code and
diagrams. Every save is a git commit, so nothing is ever lost. Open **Notes**:

![The Notes screen with a sheet for Images and layers, including a diagram and a Dockerfile](images/tour/05-notes.png)

- **Find:** sheets are grouped by module, and the search box looks through all of them.
- **History:** each sheet shows its versions.
- **Export:** *PDF* opens a print view (choose *Save as PDF*), *Markdown* downloads one file,
  *Zip* downloads every sheet and diagram.
- **Still to do:** above each sheet, the topic's open concepts and outcomes, live from the
  roadmap, so the sheet and the roadmap never disagree.
- **From the roadmap:** the note icon next to a topic opens its sheet.
- **Write by hand:** *New sheet* picks a topic and opens the editor; *Edit sheet* changes an
  existing one. Switch between *Write* and *Preview*, and use *Add SVG diagram* to upload a
  diagram, which is cleaned and inserted where your cursor is. *Save sheet* makes a version,
  just like an agent save. On the roadmap's edit mode, *Write notes* starts a sheet for a topic.

## 9. Decide on suggested changes

Plans change. When a log mentions something outside your roadmap, or when you ask
*"Review my goal and suggest changes"* (the `review_goal` playbook), the agent proposes a
change instead of making it. A number on **Changes** in the sidebar shows proposals waiting
for you:

![The Changes screen with a waiting proposal to add multi-stage builds, with its effect on coverage](images/tour/06-changes.png)

Each proposal says what would change, why, and how it moves your coverage (adding a topic
makes the goal bigger, so your percentage drops a little). Press **Approve** or **Reject**,
or answer in chat with your reason. Below the proposals, **History** lists every change made
through your agent or the dashboard, newest first.

## 10. Check your progress

After a week or two of planning and logging, ask:

> How am I doing against my target date?

Or open **Progress**. This is what it looks like after two weeks:

![The Progress screen: on track, coverage over time, hours per day and each module by mastery level](images/tour/07-progress.png)

- **The sentence at the top** says whether you're on track and when you'd finish at your
  recent pace.
- **Pace** is measured in *roadmap hours*: topic estimates weighted by mastery. It counts what
  you learned, not just time spent, so two hours of rereading counts less than two hours
  that moved topics up a level.
- **The charts** show coverage over time, hours logged per day, and each module by level.
  Every chart has **Show table** if you'd rather read the numbers.

### Revise what you learned

A topic you have learned comes back for a short revision 1, 3, 7, 21 and 60 days later (then
every 60 days), so it stays fresh. **Now** lists what is *Due for revision*. Go over the topic
from memory first, then check your notes, and press:

- **Good** if you remembered it: the next revision comes later.
- **Hard** if it took effort: the same gap again.
- **Forgot** if it was gone: it comes back tomorrow.

Day plans add a short *revise* block for a topic that is due; ticking it asks the same question.
A log that goes over a topic you already know counts as a good revision by itself. The clock
starts again whenever a topic's level changes, and revising never changes its level: only logs
do. The topic's details on **Roadmap** say when it is next due.

### Quiz yourself

Each note sheet on **Notes** ends with *Quizzes*: short tests on that topic, every question
checking one of its concepts or outcomes. Ask your agent:

> Quiz me on Dunder methods.

It writes a quiz from your notes (or uses one you have), asks one question at a time, and records
the result when you agree. On the dashboard, press **Take quiz**, answer, then **Check answers**.
Multiple-choice questions are marked for you; for a short answer you see the model answer and
say whether yours was *Right*, *Partly* or *Wrong*. **Save result** then:

- counts as a revision of the topic: 80% or more is *Good*, 50-79% *Hard*, below that *Forgot*;
- at 50% or more, ticks the concepts and outcomes of the questions you got right;
- if the topic is *Introduced*, you scored 80% or more, and you tick *Count this as practice*,
  raises it to *Practiced*. A quiz never goes further: *Applied* needs real work.

Write your own with **Write a quiz**, or press **Generate with AI** when a model API is set up
(the same one Plan with AI uses). Topics with a quiz show **Take quiz** under *Due for
revision* on **Now**. Undo on **Changes** takes a whole result back.

### Dates and your calendar

Every date is optional. A goal can have a target date, and so can each module and each focus.
On **Roadmap**, press **Timeline** to see the modules against the calendar: each one is a
stretch of its line up to its date, filled as far as you have covered it. Today is the yellow
mark and your target is the dashed one.

- Set a date in the field beside a module, or open *things need a date* for the goal, modules
  and focuses that have none. You can also set it under *Target date* when you edit a module.
- Nothing is refused. When dates don't fit, the Timeline says so in words: a module due after
  the goal, due before an earlier module, overdue, or *behind* when it needs more hours a week
  than you cover (your *hours per week*, or your recent pace).
- Ask your agent: *"Suggest dates for my modules."* It reads the timeline, suggests dates that
  fit your pace, and sets them only when you say yes. Undo on **Changes** puts them all back.
- Topics in a module due within two weeks come first when a day is planned (after gaps, stuck
  topics and revisions).

To see your plans in Google Calendar, Apple Calendar or Outlook, open **Settings → Calendar** and
press **Make a calendar link**. Copy the link (it is shown once) and subscribe to it in your
calendar app. It shows each day plan (blocks with a start time as timed events), target dates,
and one *Revise: N topics* event a day. It is read-only. Anyone with the link can read it, so
**Make a new link** if it leaks; the old one stops working at once.

### When you fall behind

When your pace won't reach a goal's target date, **Progress** shows a **Re-plan** card with the
pace in one sentence and two ways back, side by side:

- **Move the date**: the day you'd finish at your pace, rounded to a Sunday, or the hours a week
  it takes to keep the date you have.
- **Cut these topics**: topics you haven't started, from the end of the roadmap, until the rest
  fits. Topics you started, topics in a focus and prerequisites are never suggested. Untick any
  you want to keep; the card shows coverage before and after.

Your choice applies at once as one roadmap edit, and **Undo** on **Changes** takes it back.
Your agent offers the same choice as a proposal for you to approve, once; if you say no, it
waits a week before asking again.

### How I learn

**Settings → How I learn** is a page in your own words: what works for you, what doesn't, when
you study best, how you like to be quizzed. Your agent reads it before planning, Plan with AI
and *Generate with AI* quizzes follow it. When your agent notices something ("short evening
blocks work better"), it asks first, then adds one dated line under *Noticed by your agent*. It
never changes what you wrote, and you can edit or remove its lines.

### Your weekly review

Once a week (weeks run Monday to Sunday), ask:

> Do my weekly review.

The review sits at the top of **Progress**, with arrows to step back through earlier weeks:

- **Moved**: topics whose level changed and the concepts and outcomes you marked, from your
  logs. Only what your logs recorded counts; a ticked block is effort, not progress.
- **Stuck**: topics introduced a week or more ago and not practised since, blocks you skipped
  (with your note), logs still waiting to be matched, and focuses with nothing finished.
- **Decisions**: suggested changes waiting on **Changes**, and whether you are behind your
  target date.
- **The written part**: your agent writes a short summary and one to three next actions; you add
  your own reflection with *Edit*, or write the whole review yourself.

Your first review is a *first snapshot*: there is nothing to compare it with yet. From the second
one on, the figures say how the week compares with your last review.

## 11. Undo a mistake

Logged the wrong day, or the agent matched something it shouldn't have? Say:

> Undo the last change.

The agent first tells you what it would undo, and does it only when you agree. Ask again to
step further back. Undone steps stay on the Changes screen, marked *Undone*. Notes go back
to their previous version from git history.

You can also undo from the dashboard: **Undo last change** on the Changes screen shows what it
would reverse and asks you to confirm. Everything you do by hand (roadmap edits, plans, logs,
levels, resources, notes, settings) undoes the same way, one step at a time. Changes marks
each step with who made it: *you*, your *agent* or *AI*.

One exception: an approved proposal can't be undone directly. The agent proposes the reverse
change instead, and you approve that.

## Learn more than one thing

Start another roadmap any time: **New roadmap** on Roadmap, or ask your agent for one. Roadmap
then shows all of them as tiles; click one to open it. The other screens have a *Roadmap*
picker, and the tracker remembers your choice as you move between screens.

With two or more running roadmaps, **Now** shows every roadmap's focuses and one combined day: each roadmap's plan in
its own section, and a line showing how much of your *Hours a day* (Settings) is planned. Your
hours are shared: plan Python for 2 hours on a 3-hour day, and a new Docker plan starts with
the 1 hour left. Choose **Only this roadmap** to see just one.

Busy with one subject for a while? **Pause** the other roadmap (next to its title on
Roadmap). It keeps its progress and notes but drops out of Now and planning until you
**Resume** it.

## Delete a goal

Changed your mind about a goal? Ask the agent (*"Delete my Docker goal"*) or scroll to the
bottom of the Roadmap screen, press **Delete this goal** and type the goal's title to confirm.
The roadmap, its plans, logs and progress, proposals and note sheets go. Resources stay in
your library, and your notes stay in the notes folder's git history. This can't be undone.

## 12. Your daily routine

That's the whole loop. Most days you only need three sentences:

| When | Say |
| --- | --- |
| Every week or two | Pick a focus on **Roadmap** (or *"Make a focus for …"*) |
| Before studying | *"Plan my day: 2 hours, practice."* (optional) |
| While studying | Tick topics (and blocks) on **Now** |
| After studying | *"Log my day: … About 2 hours."* |
| When you take notes | *"Organise these into my sheet for …"* |
| Weekly | *"How am I doing against my target date?"* |
| Now and then | *"Review my goal and suggest changes."* |
| Oops | *"Undo the last change."* |
| Done with a goal | *"Delete my … goal."* |

---

## On your phone

The dashboard works on a phone browser too, with a tab bar at the bottom. If the tracker
runs on another machine on your network, open `http://<that-machine's-address>:8765` (add
the host to `LT_ALLOWED_HOSTS` in `.env` if needed).

<img src="images/tour/08-phone.png" alt="The Now screen on a phone, with the tab bar at the bottom" width="320">

## Where your data lives

Everything is in the `./data` folder next to `docker-compose.yml`: the database, your
resources, and your notes as plain Markdown files in a git repository. Back up that one
folder and you've backed up everything. See [Your data](../README.md#your-data) in the
README.

## Troubleshooting

- **The agent says it has no learning tools.** Check the server is added (`claude mcp list`
  in Claude Code), that the tracker is running (`docker compose ps`), and restart the agent
  client after changing its config.
- **The dot says Offline.** The dashboard lost the tracker. Run `docker compose ps` and
  `docker compose logs`; it reconnects by itself once the tracker is back.
- **The agent gets "Sign in to continue".** Its token is missing or was revoked. Create a
  new one in Settings → Agent tokens and update the agent's config.
- **Forgot your password.** Select *Forgot password?* on the sign-in screen. The code arrives
  by email if mail is set up ([Password reset email](../README.md#password-reset-email));
  otherwise find it with `docker compose logs | grep code`.
- **"This server needs a token."** You run with `LT_AUTH=off` and set `LT_API_TOKEN`. Open
  `http://localhost:8765/?token=<your token>` once, and give your agent the token as
  `Authorization: Bearer <token>`.
- **"Today" is the wrong day.** Tell the agent your time zone (step 3).
- **A scanned PDF gives no text.** PDFs without a text layer can't be read yet. Paste the
  table of contents into the chat instead.

More in the README's [Troubleshooting](../README.md#troubleshooting).
