---
version: 1
slug: "frontend-src-app-tsx"
primary_target: "frontend/src/App.tsx"
related_targets: ["frontend/src/screens/Today.tsx","frontend/src/screens/Roadmap.tsx"]
---

# Dashboard (all screens)

Scope: the whole Learning Tracker dashboard (Today, Roadmap, Progress, Logs, Notes, Changes). Mode: Operate.
Audience: one developer-learner, laptop, morning and evening, beside an agent chat; light and dark follow the system.
Job: see today's plan first, then where they are on the roadmap and whether they're on pace.
Constraints: standard web controls and navigation; mastery never by colour alone; agent writes, UI reads.
Chosen direction: Transit line (the learner chose it over the dealt lead, Greenhouse). Roll ran degraded (no catalog).

## Direction contract

THESIS: The roadmap is a transit network: modules are coloured lines, topics are stations, mastery is how filled each station is. Refuses the grey-panel dashboard with one indigo accent and pip bars.

OWN-WORLD: Signage navy rail; tiled-white ground (light) or night-platform navy (dark); six saturated line colours, one per module, shown as round numbered line bullets; cobalt for actions, signal yellow for "you are here". Overpass (road-sign lineage) for headings and numbers, Inter for text.

STORY: The learner sees their next stops for today, follows the line to see what's behind and ahead, and trusts that every filled station came from a log.

FIRST VIEWPORT: Today opens at "/": date and hours on the left, a strip map down the page with one station per block (time, module bullet, title, steps), the current block marked "you are here"; the rail stays left with the live dot.

FORM: Strip map (line diagram) as the signature move, used on Today and Roadmap; candidate 1 of my list (the user's pick over assigned 5). seed:68ffc20a86a17707

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
