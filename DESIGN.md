---
name: Learning Tracker
description: A learning roadmap drawn as a transit network. Modules are coloured lines, topics are stations, and today's plan is a strip map.
colors:
  # Action and wayfinding
  primary: "#1d4ed8"
  primary-hover: "#1a3fae"
  on-primary: "#ffffff"
  focus: "#1d4ed8"
  signal: "#ffcd1f"
  on-signal: "#121722"
  # The rail (signage navy)
  rail: "#0e2341"
  rail-2: "#173159"
  rail-ink: "#f2f5fa"
  rail-subtle: "#aab8cc"
  # Module lines, in module order
  line-1: "#b8480b"
  line-2: "#0a776f"
  line-3: "#6a3fc0"
  line-4: "#156ea6"
  line-5: "#ae2868"
  line-6: "#557b10"
  line-none: "#8a909a"
  on-line: "#ffffff"
  # Ground (light: tiled white)
  canvas: "#f3f5f8"
  surface-1: "#ffffff"
  surface-2: "#e8ecf1"
  surface-3: "#dce2e9"
  hairline: "#d5dce5"
  hairline-strong: "#b6c0cd"
  ink: "#121722"
  ink-muted: "#323a48"
  ink-subtle: "#535d6c"
  ink-tertiary: "#8a909a"
  # Status
  success: "#17773a"
  warning: "#8f5c00"
  danger: "#c22f2c"
  # Dark theme (night platform), applied under prefers-color-scheme: dark
  canvas-dark: "#0a1120"
  surface-1-dark: "#101a2d"
  surface-2-dark: "#16223a"
  surface-3-dark: "#1d2a45"
  hairline-dark: "#223050"
  hairline-strong-dark: "#33446a"
  ink-dark: "#f1f4f9"
  ink-muted-dark: "#cbd4e2"
  ink-subtle-dark: "#93a0b7"
  ink-tertiary-dark: "#5f6d88"
  primary-dark: "#4f86ff"
  primary-hover-dark: "#8cb0ff"
  on-primary-dark: "#06102a"
  rail-dark: "#060c18"
  rail-2-dark: "#132241"
  line-1-dark: "#ff8a3d"
  line-2-dark: "#2fc4b4"
  line-3-dark: "#a684f5"
  line-4-dark: "#4fb0f0"
  line-5-dark: "#f065a6"
  line-6-dark: "#9ccc45"
  on-line-dark: "#0a1120"
  success-dark: "#46c573"
  warning-dark: "#f2b640"
  danger-dark: "#ff6f6b"
typography:
  display:
    fontFamily: "Overpass Variable, Overpass, Inter Variable, system-ui, sans-serif"
    fontSize: "2.75rem"
    fontWeight: 800
    lineHeight: 1.05
    letterSpacing: "-0.03em"
  title:
    fontFamily: "Overpass Variable, Overpass, Inter Variable, system-ui, sans-serif"
    fontSize: "1.625rem"
    fontWeight: 750
    lineHeight: 1.15
    letterSpacing: "-0.02em"
  heading:
    fontFamily: "Overpass Variable, Overpass, Inter Variable, system-ui, sans-serif"
    fontSize: "1.0625rem"
    fontWeight: 700
    lineHeight: 1.3
    letterSpacing: "-0.01em"
  body:
    fontFamily: "Inter Variable, Inter, system-ui, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.6
  body-sm:
    fontFamily: "Inter Variable, Inter, system-ui, sans-serif"
    fontSize: "0.875rem"
    fontWeight: 400
    lineHeight: 1.5
  caption:
    fontFamily: "Inter Variable, Inter, system-ui, sans-serif"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.4
  reading:
    fontFamily: "Inter Variable, Inter, system-ui, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.7
  mono:
    fontFamily: "JetBrains Mono Variable, JetBrains Mono, ui-monospace, monospace"
    fontSize: "0.8125rem"
    fontWeight: 400
    lineHeight: 1.6
rounded:
  xs: "4px"
  sm: "6px"
  md: "10px"
  lg: "14px"
  full: "9999px"
spacing:
  page-x-phone: "20px"
  page-x-desk: "48px"
  rail-width: "236px"
  content-max: "880px"
  reading-max: "68ch"
components:
  button-primary:
    backgroundColor: "{colors.primary}"
    textColor: "{colors.on-primary}"
    rounded: "{rounded.md}"
    height: "32px"
    padding: "0 12px"
  button-primary-hover:
    backgroundColor: "{colors.primary-hover}"
  button-secondary:
    backgroundColor: "{colors.surface-1}"
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.full}"
    height: "36px"
    padding: "0 16px"
  line-bullet:
    backgroundColor: "{colors.line-1}"
    textColor: "{colors.on-line}"
    rounded: "{rounded.full}"
    size: "28px"
  you-are-here:
    backgroundColor: "{colors.signal}"
    textColor: "{colors.on-signal}"
    rounded: "{rounded.full}"
    height: "24px"
    padding: "0 10px"
  mastery-chip:
    backgroundColor: "{colors.surface-1}"
    textColor: "{colors.ink-muted}"
    rounded: "{rounded.full}"
    height: "24px"
    padding: "0 10px 0 6px"
  module-panel:
    backgroundColor: "{colors.surface-1}"
    rounded: "{rounded.lg}"
    padding: "16px 20px"
  nav-item-active:
    backgroundColor: "{colors.rail-2}"
    textColor: "{colors.rail-ink}"
    rounded: "{rounded.md}"
    height: "36px"
  select:
    backgroundColor: "{colors.surface-1}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
    height: "36px"
---

# Design System: Learning Tracker

## Overview

**Creative North Star: "The Transit Line"**

The learning roadmap is a transit network. Each module is a line with its own colour and a numbered round bullet. Each topic is a station on that line, filled as far as the learner has got. Today's plan is a strip map: the day's blocks are stops in time order, and the next open one is marked "you are here" in signal yellow. A signage-navy rail holds the navigation, as a sign holds a station name.

The dashboard follows the system theme. Light is a tiled white wall, like a platform. Dark is a night platform in deep navy. Both carry the same lines, stations and signal. The energy is warm but focused: saturated line colours and Overpass numerals give the screen life, while one sans for reading and plenty of space keep it calm.

This is an operating tool, not a poster. Controls, forms and navigation stay standard, and the transit world lends only type, colour, density and the signature strip map.

**Key Characteristics:**
- Modules are lines: one saturated colour each, shown as numbered round bullets.
- Topics and plan blocks are stations on a vertical line, with mastery shown by how full the station is.
- Signal yellow means "you are here", and nothing else.
- Overpass, from road-sign lettering, sets headings and every number. Inter sets everything you read.
- Light and dark follow the system.

## Colors

The palette is wayfinding colour on a quiet ground: cobalt for actions, six line colours for modules, one signal yellow for the current place, and a navy rail.

### Primary
- **Cobalt** (primary): buttons that act, links, focus rings and the progress fill. It is never a module line and never a mastery level, so blue always means "you can do something here".

### Secondary
- **Line colours** (line-1 to line-6): tangerine, teal, violet, sky, magenta and olive, assigned by module order and repeating after six. They draw the line through a module's topics, the module's bullet, its station marks, and its bars on Progress. Dark-theme lines are brighter versions (line-*-dark) with dark numerals on the bullets (on-line-dark).
- **Signal yellow** (signal): the "you are here" pill, the ring around the current station, the active nav icon, the waiting-changes count and the text selection. Ink on it is always navy (on-signal).

### Tertiary
- **Signage navy** (rail, rail-2): the navigation rail in both themes, with rail-ink for active labels and rail-subtle for the rest.

### Neutral
- **Tiled white ground** (canvas, surface-1/2/3, hairlines): a cool white canvas with a faint 28×14px tile grid drawn in hairline at 30%, light theme only. Surfaces step up to pure white for panels and down to cooler greys for tracks and code.
- **Night platform** (canvas-dark and the other *-dark neutrals): deep navy steps with no grid.
- **Ink** (ink, ink-muted, ink-subtle, ink-tertiary): words use ink-subtle or brighter. ink-tertiary is for icons, rules and empty stations only.

### Named Rules
**The Signal Rule.** Signal yellow marks where the learner is, or what is waiting for them. It never decorates. One "you are here" per plan.

**The Blue Means Act Rule.** Cobalt is reserved for actions, links and progress. Mastery is never drawn in cobalt.

**The One Line One Colour Rule.** A module keeps its line colour on every screen: its bullet, stations, plan blocks and Progress bars.

## Typography

**Display Font:** Overpass (variable, self-hosted via @fontsource)
**Body Font:** Inter (variable)
**Label/Mono Font:** JetBrains Mono, for code and file paths only

Overpass comes from highway-sign lettering, so it gives headings and numerals the voice of a sign. Inter is quieter and does all running text.

### Hierarchy
- **Display** (800, 2.75rem, 1.05): today's date on Today and the coverage percentage on Roadmap. On phones the date drops to 2rem.
- **Title** (750, 1.625rem, 1.15): the goal name and "No plan for today yet".
- **Heading** (700, 1.0625rem, 1.3): plan block titles, module names and section headings.
- **Body** (400, 0.9375rem, 1.6): running text, at most 68ch wide.
- **Body small / caption** (0.875rem and 0.8125rem): metadata, sources and chips.
- **Reading** (1rem, 1.7): note sheets on Notes.

### Named Rules
**The Signage Numerals Rule.** Times, durations, percentages and counts are set in Overpass with tabular figures (the `numerals` utility), in bold, so they read like a departure board.

**The Two Faces Rule.** Overpass for headings and numbers, Inter for words. Monospace is never a costume; it is only for code and paths.

## Layout

A fixed navy rail (236px) sits on the left on wide screens. On phones it becomes a top bar plus a six-tab bottom bar. Content sits in a single column up to 880px wide, with 48px side padding on desktop and 20px on phones. Today opens at "/", and Roadmap lives at "/roadmap".

The strip map uses a fixed grid. On desktop the columns are time (56px), line and station (44px), content, and duration. On phones the time and duration move into a meta row under each block, so the line and stations keep the left edge. At 390×844 the current station shows above the fold.

### Named Rules
**The Line Runs Through Rule.** On a strip map the line is continuous from the first station to the last. On Today each block's segment takes its module's colour, so a change of colour shows a change of line.

## Elevation & Depth

The interface is flat. Depth comes from surface steps and hairlines, not shadows. The one shadow is the small tooltip on Progress bars (0 4px 16px at 18% black). Module panels on Roadmap are white surfaces with a hairline border. Expanded topic detail inside them is a tinted inset, not another bordered card.

## Shapes

- Everything wayfinding is round: line bullets, station marks, the "you are here" pill, mastery chips, secondary buttons and progress tracks (full radius).
- Panels and inputs use gentle corners (10px, or 14px for module panels).
- Station marks are 16-unit SVG circles with a 2.5-unit ring in the line colour:
  - hollow for not started;
  - a centre dot for introduced;
  - the right half filled for practiced;
  - solid for applied.
- A parent topic with subtopics is an interchange: a horizontal capsule outline on the line.

## Components

### Buttons
- **Primary** (cobalt fill, white text, 10px radius, 32px tall): the one action in a form, such as Approve or "Plan today with AI".
- **Secondary** (white pill with a strong hairline border, 36px tall): "Replan with AI" and the export buttons. Hover darkens the border and the text.
- **Quiet text buttons** (Skip, Show table): caption text that underlines on hover.

### Chips
- **Mastery chip:** a white pill holding a station mark in the module's line colour and the level word ("Introduced"). It never shows colour alone.
- **Status pill:** "Active · v1" is an outlined pill. "Draft" is a signal-yellow pill.

### Cards / Containers
- **Module panel** (Roadmap): a white rounded panel. Its header shows:
  - the large line bullet;
  - the module name in Overpass and its milestone;
  - a station strip, a short line with one station per topic, filled by mastery;
  - the coverage percentage.
  Opening the panel shows the module guide and the vertical line through its topics.

### Inputs / Fields
Selects and inputs use white fill, a strong hairline border and a 10px radius at 36px height. Focus shows a 2px focus-colour outline at 2px offset. On phones the goal select fills the rest of the header row, with a 13rem minimum.

### Navigation
The navy rail. The active item has a rail-2 background, rail-ink text, a heavier icon stroke and a signal-yellow icon. Inactive items are rail-subtle and brighten on hover. The live-updates dot sits at the bottom: green when live, red when offline.

### Strip Map (signature)
Today's plan, top to bottom:
- **Station:** each block's station is its checkbox. It is a 30px circle with a 5px ring in the line colour; ticking fills it with the line colour and shows a check.
- **You are here:** the first open block gets a 4px signal ring and a "You are here" pill after its title.
- **Done and skipped:** done titles are struck through. Skipped blocks dim their segment and carry a "Skipped" pill.
- **Topic row:** a small line bullet, the topic path and a mastery chip.

**The Station Is The Checkbox Rule.** The learner ticks a block by filling its station. There is no separate checkbox column.

## Do's and Don'ts

### Do:
- **Do** give every module its line colour everywhere it appears, assigned by module order.
- **Do** show mastery by station shape plus a word, and never by colour alone.
- **Do** set times, durations and percentages in Overpass numerals.
- **Do** keep word contrast at 4.5:1 or better in both themes, using ink-subtle or brighter for text.
- **Do** let the system theme decide light or dark, and check new screens in both.

### Don't:
- **Don't** use signal yellow for anything but the current place or something waiting.
- **Don't** use cobalt for mastery levels or module lines.
- **Don't** put a kicker or eyebrow label above a heading. Status pills go after the title.
- **Don't** add one-sided border bars, gradient text or decorative shadows.
- **Don't** nest bordered cards. Detail inside a panel is a tinted inset.
- **Don't** use emoji or Unicode glyphs as icons. Icons come from lucide-react, or authored SVG for stations.
