---
version: 0.1.0
name: Learning Tracker design system
description: >
  A near-black, product-craft interface for a glanceable learning dashboard. Adapted from the
  Linear entry in VoltAgent/awesome-design-md (MIT): its canvas/surface ladder, hairline
  borders, single lavender accent and tight radii, re-scaled for an app (Operate mode) rather
  than a marketing page, and extended with mastery-level tokens.
source: https://github.com/VoltAgent/awesome-design-md/tree/main/design-md/linear.app

colors:
  # Surfaces: four steps above the canvas, separated by hairlines rather than shadows
  canvas: "#08090a"
  surface-1: "#0f1011"
  surface-2: "#141516"
  surface-3: "#191a1b"
  hairline: "#23252a"
  hairline-strong: "#34343a"
  # Ink
  ink: "#f7f8f8"
  ink-muted: "#d0d6e0"
  ink-subtle: "#8a8f98"
  ink-tertiary: "#62666d"
  # The one accent
  primary: "#5e6ad2"
  primary-hover: "#828fff"
  on-primary: "#ffffff"
  focus-ring: "#828fff"
  # Status
  success: "#27a644"
  warning: "#d9a13b"
  danger: "#e5484d"
  # Mastery levels (always paired with a word and filled pips, never colour alone)
  mastery-0: "#34343a"   # not started: hairline-strong, empty
  mastery-1: "#4c5196"   # introduced: dimmed accent, 1/3 fill
  mastery-2: "#5e6ad2"   # practiced: accent, 2/3 fill
  mastery-3: "#27a644"   # applied: success, full fill

typography:
  fontFamily:
    sans: "Inter Variable, Inter, system-ui, sans-serif"
    mono: "JetBrains Mono Variable, JetBrains Mono, ui-monospace, monospace"
  scale:                  # app scale; marketing display sizes are intentionally dropped
    display:   { size: 32px, weight: 600, lineHeight: 1.15, tracking: -0.8px }   # one number per screen (coverage)
    title:     { size: 20px, weight: 600, lineHeight: 1.25, tracking: -0.3px }   # screen title
    heading:   { size: 15px, weight: 600, lineHeight: 1.35, tracking: -0.1px }   # card / section
    body:      { size: 14px, weight: 400, lineHeight: 1.55, tracking: 0 }
    body-sm:   { size: 13px, weight: 400, lineHeight: 1.5,  tracking: 0 }
    caption:   { size: 12px, weight: 500, lineHeight: 1.4,  tracking: 0.1px }
    mono:      { size: 12.5px, weight: 400, lineHeight: 1.5 }
    reading:   { size: 16px, weight: 400, lineHeight: 1.7, measure: 68ch }       # Notes screen only
  numerals: tabular-nums for every figure that updates

rounded: { xs: 4px, sm: 6px, md: 8px, lg: 12px, pill: 9999px }

spacing: { "1": 4px, "2": 8px, "3": 12px, "4": 16px, "5": 24px, "6": 32px, "7": 48px }

elevation: >
  None. Depth comes from the surface ladder (canvas -> surface-1 -> surface-2) and 1px
  hairlines. Overlays (menus, dialogs) use surface-3 with a hairline-strong border.

motion:
  durations: { fast: 120ms, base: 180ms }
  easing: "cubic-bezier(0.2, 0, 0, 1)"
  rule: >
    Motion only signals change: a value that the agent just updated flashes its row
    background from primary at 12% opacity to transparent over 900ms. No entrance
    animations. Everything collapses to instant under prefers-reduced-motion.

components:
  sidebar:      { width: 232px, background: canvas, item: "body-sm, 32px tall, rounded.sm; active = surface-2 + ink" }
  card:         { background: surface-1, border: "1px hairline", rounded: lg, padding: 20px }
  stat:         { label: "caption, ink-subtle", value: "display or title, ink, tabular-nums" }
  progress-bar: { height: 6px, track: surface-3, fill: primary, rounded: pill }
  mastery-chip: { height: 20px, rounded: xs, caption, "three rising pips filled up to the level + word" }
  button-primary:   { background: primary, text: on-primary, rounded: md, padding: "6px 12px", body-sm 500 }
  button-secondary: { background: surface-2, border: "1px hairline", text: ink, rounded: md }
  live-dot:     { size: 6px, color: success when connected, ink-tertiary when reconnecting }
  empty-state:  { "heading + one sentence + the exact phrase to say to the agent, in mono" }
---

# Learning Tracker design system

## Point of view

The dashboard is a quiet instrument panel next to a chat window. The learner looks at it
for two seconds between agent turns, so each screen leads with one number and one list,
and everything else recedes into the surface ladder. One accent colour marks progress and
interaction; status colours appear only for meaning (applied = green, warnings, errors).

## Why this base

From awesome-design-md, the Linear system fits best: it is built for product UI that is
read all day, has a disciplined dark surface ladder that keeps dense data calm, and uses a
single chromatic accent, which maps directly onto "progress". Its marketing display sizes
are dropped in favour of an app scale.

## Rules

- **No data entry UI.** Empty states teach the phrase to say to the agent, shown in mono.
- **Every figure is traceable.** Coverage and mastery link to the action log entry that set them.
- **Mastery never by colour alone.** Chips carry filled pips and a word.
- **Live, not loud.** A change highlights the changed row once; no toasts for agent actions.
- **Hairlines over shadows.** No drop shadows, gradients or glassmorphism.
- **Numbers use tabular figures** so updating values do not jitter.
- **Reading mode** (Notes) switches to the 16px reading style with a 68ch measure.
