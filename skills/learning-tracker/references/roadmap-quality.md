# Building a detailed roadmap

A roadmap is the learner's syllabus. They should be able to open any topic on the dashboard
and know what to learn, how to learn it, and how to tell when they're done, without opening
another page first. Resources are where to study; the roadmap is what to study.

## The shape

```
Goal                "AI engineer, ready for a junior role by June"
└─ Module           a stage, 10–40 h, ends with a milestone
   └─ Section       a group of topics, e.g. "Learn OOP" (title, optional description)
      ├─ Topic      atomic: one thing to learn, 30 min–2 h (fits one day)
      └─ Subsection optional, one level only, holds topics
         └─ Topic
```

Send it as JSON to `draft_roadmap`:

```json
{"title": "Python for backend", "modules": [
  {"title": "Python for backend", "description": "…", "milestone": "Ship a small typed service",
   "sections": [
     {"title": "Learn OOP", "description": "Classes the Python way.",
      "topics": [{"title": "Python classes", "est_hours": 1, "…": "…"},
                 {"title": "Constructors", "est_hours": 0.5, "…": "…"}],
      "subsections": [{"title": "Dunder methods", "topics": [{"title": "__repr__ and __eq__", "est_hours": 1}]}]}
   ]}
]}
```

Every node gets an id when saved; the learner picks modules, sections or single topics by id
for a focus, and finishing a topic there moves the roadmap. Sections carry no hours: their
topics do. Every topic has:

| Field | What to write | Example (Python data model) |
| --- | --- | --- |
| `title` | A plain name for the skill, not a code or a page name | "The Python data model" |
| `description` | 1–2 sentences: what it is and why it matters for *this* goal | "How objects plug into the language through special methods. Every library you'll use (NumPy, PyTorch, Pydantic) relies on it." |
| `concepts` | 3–10 specific ideas, terms, techniques | "dunder methods (`__len__`, `__getitem__`, `__iter__`)", "`__repr__` vs `__str__`", "mutability and identity", "hashability", "the iteration protocol" |
| `outcomes` | 1–4 checkable "can do" statements | "Write a class that works with `len()`, `in`, slicing and `for`", "Explain why a list can't be a dict key" |
| `approach` | Markdown: the order, what to read (section), exercises, a small build | "1. Read *Fluent Python* ch. 1 (sources).\n2. Re-implement a card deck class.\n3. Make a `Vector` type with `+`, `abs()` and `==`.\n4. Explain hashability in your notes." |
| `est_hours` | Honest time to reach *applied* for this learner, at most 2 | 1.5 |
| `sources` | Resource id + section index + a note | `{resource_id: 4, section: 2, note: "ch. 1, skip the history"}` |

Modules have a `milestone` (a concrete thing built or done) and a `description` (what the
stage covers, why, how its sections fit together, which resources to use; Markdown).

The server returns `gaps` from `draft_roadmap` / `set_goal_structure` and refuses
`activate_goal` until every topic has a description, at least 3 concepts, an outcome and an
approach, no topic is over 2 h, and every module has a milestone. Sections nest two levels at
most; a topic never holds anything.

## Method

1. **Read before you outline.** `ingest_resources`, then skim each outline and
   `read_resource` the sections that define scope (contents pages, syllabus, chapter intros).
   Use `search_resources` to find where a concept is covered across resources.
2. **List the competencies the goal needs.** Ask: what must they be able to *do* at the end?
   Work backwards to the knowledge each needs.
3. **Group into modules by stage**, ordered by prerequisites. Each module ends in something
   they build.
4. **Break modules into sections, and sections into topics of 30 min–2 h.** One topic must
   fit one day, so the learner can finish it inside a focus by itself. Anything bigger is
   several topics (or a subsection). A section only groups: its topics carry the detail and
   hours. Name topics so a learner can pick them: "Constructors", not "Part 2".
5. **Fill every topic** with concepts, outcomes and approach. Write them yourself from the
   resources and your own knowledge. A pointer such as "Chapter 1 Guideline - DEV › DEV-01"
   is a source to cite, not content.
6. **Estimate for this learner.** Beginners take 1.5–2× an expert's guess. Check the total
   against `hours_per_week` × weeks to the target date, and say so if it doesn't fit.
7. **Cite sources** per topic: the resource id and section index from the outline, with a
   note ("pages 40–55", "02:12:51–05:38:40 of the video"). For a video, cite the chapter's
   section index and the exact time range, and put a link to the moment in the approach
   (`https://youtu.be/<id>?t=<seconds>`).
8. **Show the outline** that `draft_roadmap` returns, with the total hours. Revise until they
   approve, then `activate_goal`.

## Worked example: a guideline that only points elsewhere

The learner gives a guideline page whose entry reads:

> DEV-01 · Python for engineers — The iScale 02:12:51–05:38:40; Fluent Python / official tutorial

**Wrong** (one topic that only points at a page):

```json
{"title": "DEV-01 · Python for engineers", "est_hours": 20,
 "description": "See the guideline page", "sources": [{"resource_id": 1, "section": 3}]}
```

**Right** (a section of atomic topics, citing the page and the resources it names):

```json
{
  "title": "Python for engineers",
  "description": "Write idiomatic, typed, testable Python: the base for every later module (APIs, data, LLM apps).",
  "topics": [
    {
      "title": "Built-in collections",
      "est_hours": 1.5,
      "description": "The four collection types and when each one fits.",
      "concepts": ["variables are references", "list, tuple, dict, set and when to use each",
                   "slicing", "truthiness"],
      "outcomes": ["Solve 10 small exercises using the right collection for each"],
      "approach": "1. Watch The iScale 02:12:51–02:45:00.\n2. Official tutorial §5.\n3. Do 10 exercises (word counts, de-duplication, grouping).",
      "sources": [{"resource_id": 1, "section": 3, "note": "DEV-01 in the guideline"}]
    },
    {
      "title": "Comprehensions and f-strings",
      "est_hours": 1,
      "description": "Readable one-line transforms and formatting.",
      "concepts": ["list, dict and set comprehensions", "conditions in comprehensions", "f-string format specs"],
      "outcomes": ["Rewrite five loops as comprehensions where it reads better"],
      "approach": "1. Tutorial §5.1.3.\n2. Rewrite your collection exercises with comprehensions."
    }
  ],
  "subsections": [
    {
      "title": "Functions",
      "topics": [
        {
          "title": "Arguments and scope",
          "est_hours": 1.5,
          "description": "How calls bind arguments, and where names are looked up.",
          "concepts": ["positional, keyword, *args, **kwargs", "default argument pitfalls", "LEGB scope"],
          "outcomes": ["Explain the mutable default argument bug"],
          "approach": "1. Fluent Python ch. 7.\n2. Write three functions that use each argument kind."
        },
        {
          "title": "Closures and decorators",
          "est_hours": 2,
          "description": "Functions as values: the basis of decorators and callbacks.",
          "concepts": ["first-class functions", "closures", "decorators", "functools.wraps"],
          "outcomes": ["Write a @timer and a @retry decorator"],
          "approach": "1. Fluent Python ch. 9.\n2. Build @timer, then @retry(times=3)."
        }
      ]
    }
  ]
}
```

Notice: the guideline page and its timestamps stay as sources; the content is written out.

## Revising and deepening

- **Draft:** fetch the current roadmap with `get_goal_tree(detail=true)`, change it, and send
  the whole thing to `draft_roadmap(goal_id=…)`.
- **Active:** propose. To deepen a thin topic, `edit_topic` with `concepts`, `outcomes`,
  `approach` (and `description`); to go further, `add_section` with smaller topics, or
  `add_topic` into a section (`section_id`).
  Keep each proposal small and say why, pointing at the learner's logs where you can.
- **Old roadmaps from before this rule** may have thin topics. When you notice one, offer a
  "deepen" proposal for it.

## Checklist before showing a draft

- [ ] Every module has a milestone the learner builds or does.
- [ ] No topic is a pointer ("see page X"); every topic has 3+ concepts, outcomes and an approach.
- [ ] Topics sit in sections; no topic is over 2 h; broad subjects are split into several topics.
- [ ] Order follows prerequisites.
- [ ] The total hours fit `hours_per_week` × weeks to the target date, or you said they don't.
- [ ] Sources cite sections, not just whole resources.
- [ ] `gaps` is empty.
