# Product

Source: the approved project plan (docs/plan.md). Facts below come from the owner's own
decisions in that plan; nothing here is inferred beyond it.

## Platform

web

## Stack

Python 3.12 + FastAPI + SQLite backend with an MCP server; React + Vite + TypeScript +
Tailwind CSS dashboard built to static files and served by FastAPI; one Docker image.

## Users

One learner (the owner), a developer who studies from roadmaps, books, blogs and courses
alongside work. They talk to an AI agent in Claude Desktop, Claude Code or Antigravity CLI
and keep the dashboard open beside it, mostly on a laptop, morning and evening.

## Product Purpose

Turn scattered learning resources into one goal with a roadmap, plan each day from real
progress, measure coverage from daily logs, and keep notes organised by topic.

## Positioning

A personal, agent-driven learning cockpit: the agent does the bookkeeping; the dashboard
makes progress visible at a glance. Data entry is never required, but always possible: every
job the agent does, the learner can do by hand.

## Operating Context

Read-mostly. The learner glances at it between chat turns: today's plan, coverage, what
changed after the last agent action. Updates arrive live. Long reading happens in Notes.
Editing is on demand: edit controls stay behind an *Edit* toggle or a single button until asked for.

## Capabilities and Constraints

- The agent writes through MCP tools only. The learner can do the same jobs on the
  dashboard (roadmap, today's plan, logs and levels, resources, notes, settings); their edits
  follow the same data rules, get warnings where the agent gets refusals, and can be undone.
- Goal changes always need the learner's approval.
- Runs locally in Docker; must later work on a VPS behind a token.
- Single user; no accounts, teams or sharing.

## Brand Commitments

None external. The visual system is the project's own "Transit line" world (see DESIGN.md):
modules as coloured lines, topics as stations, light and dark following the system. No
third-party logos or brand names in the UI.

## Evidence on Hand

The plan document with flows, data model and screen list. No usage data yet.

## Product Principles

1. Progress must be traceable: every percentage links back to the log or change that caused it.
2. Calm by default: one accent, quiet surfaces, motion only to show change.
3. Glanceable first, detailed on demand.
4. The agent is the usual author; the UI never pretends the learner must type, and never
   stops them when they want to.

## Accessibility & Inclusion

WCAG 2.2 AA contrast on dark surfaces, full keyboard navigation, visible focus, respects
prefers-reduced-motion, mastery levels never conveyed by colour alone (label + shape).
