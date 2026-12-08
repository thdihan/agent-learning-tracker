# Building a detailed roadmap

A roadmap is the learner's syllabus. They should be able to open any topic on the dashboard
and know what to learn, how to learn it, and how to tell when they're done, without opening
another page first. Resources are where to study; the roadmap is what to study.

## The shape

```
Goal            "AI engineer, ready for a junior role by June"
└─ Module       a stage, 10–40 h, ends with a milestone
   └─ Topic     a unit, 30 min–2 h (or a group of subtopics)
      └─ Subtopic  a unit, 30 min–2 h (one level only)
```

Every topic that carries hours (a topic without subtopics, or a subtopic) has:

| Field | What to write | Example (Python data model) |
| --- | --- | --- |
| `title` | A plain name for the skill, not a code or a page name | "The Python data model" |
| `description` | 1–2 sentences: what it is and why it matters for *this* goal | "How objects plug into the language through special methods. Every library you'll use (NumPy, PyTorch, Pydantic) relies on it." |
| `concepts` | 3–10 specific ideas, terms, techniques | "dunder methods (`__len__`, `__getitem__`, `__iter__`)", "`__repr__` vs `__str__`", "mutability and identity", "hashability", "the iteration protocol" |
| `outcomes` | 1–4 checkable "can do" statements | "Write a class that works with `len()`, `in`, slicing and `for`", "Explain why a list can't be a dict key" |
| `approach` | Markdown: the order, what to read (section), exercises, a small build | "1. Read *Fluent Python* ch. 1 (sources).\n2. Re-implement a card deck class.\n3. Make a `Vector` type with `+`, `abs()` and `==`.\n4. Explain hashability in your notes." |
| `est_hours` | Honest time to reach *applied* for this learner | 6 |
| `sources` | Resource id + section index + a note | `{resource_id: 4, section: 2, note: "ch. 1, skip the history"}` |

Modules have a `milestone` (a concrete thing built or done) and a `guide_md` (what the stage
covers, why, how its topics fit together, which resources to use).

The server returns `gaps` from `draft_roadmap` / `set_goal_structure` and refuses
`activate_goal` until every topic has a description, at least 3 concepts, an outcome and an
approach, no leaf is over 2 h, and every module has a milestone.

## Method

1. **Read before you outline.** `ingest_resources`, then skim each outline and
   `read_resource` the sections that define scope (contents pages, syllabus, chapter intros).
   Use `search_resources` to find where a concept is covered across resources.
2. **List the competencies the goal needs.** Ask: what must they be able to *do* at the end?
   Work backwards to the knowledge each needs.
3. **Group into modules by stage**, ordered by prerequisites. Each module ends in something
   they build.
4. **Break modules into topics of 30 min–2 h.** One topic must fit one day's plan, so the learner can add it to today by itself. Anything bigger becomes a parent topic with
   subtopics. A parent topic needs a description; its subtopics carry the detail and hours.
5. **Fill every topic** with concepts, outcomes and approach. Write them yourself from the
   resources and your own knowledge. A pointer such as "Chapter 1 Guideline - DEV › DEV-01"
   is a source to cite, not content.
6. **Estimate for this learner.** Beginners take 1.5–2× an expert's guess. Check the total
   against `hours_per_week` × weeks to the target date, and say so if it doesn't fit.
7. **Cite sources** per topic: the resource id and section index from the outline, with a
   note ("pages 40–55", "02:12:51–05:38:40 of the video").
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

**Right** (a parent topic with real subtopics, citing the page and the resources it names):

```json
{
  "title": "Python for engineers",
  "est_hours": 26,
  "description": "Write idiomatic, typed, testable Python: the base for every later module (APIs, data, LLM apps).",
  "sources": [{"resource_id": 1, "section": 3, "note": "DEV-01 in the guideline"}],
  "subtopics": [
    {
      "title": "Core syntax and built-in types",
      "est_hours": 4,
      "description": "The everyday language: names, control flow and the four collection types.",
      "concepts": ["variables are references", "int/float/str/bytes", "list, tuple, dict, set and when to use each",
                   "slicing", "comprehensions", "truthiness", "f-strings"],
      "outcomes": ["Solve 10 small exercises using the right collection for each",
                   "Rewrite loops as comprehensions where it reads better"],
      "approach": "1. Watch The iScale 02:12:51–03:10:00.\n2. Official tutorial §3–5.\n3. Do 10 exercises (e.g. word counts, de-duplication, grouping)."
    },
    {
      "title": "Functions, scope and closures",
      "est_hours": 3,
      "description": "Functions as values: the basis of decorators, callbacks and functional pipelines.",
      "concepts": ["positional, keyword, *args, **kwargs", "default argument pitfalls", "LEGB scope",
                   "closures", "first-class functions", "lambda", "decorators"],
      "outcomes": ["Write a @timer and a @retry decorator", "Explain the mutable default argument bug"],
      "approach": "1. Fluent Python ch. 7 and 9.\n2. Build @timer, then @retry(times=3).\n3. Note the default-argument pitfall in your sheet."
    },
    {
      "title": "The data model and OOP",
      "est_hours": 5,
      "description": "How classes plug into Python's syntax; dataclasses for plain data.",
      "concepts": ["classes and instances", "dunder methods", "__repr__ vs __str__", "properties",
                   "inheritance vs composition", "dataclasses", "hashability"],
      "outcomes": ["Build a Vector class supporting +, abs(), == and repr", "Model a small domain with dataclasses"],
      "approach": "1. Fluent Python ch. 1, 5, 11.\n2. Build Vector.\n3. Re-model a JSON payload as dataclasses."
    },
    {
      "title": "Iterators, generators and itertools",
      "est_hours": 3,
      "description": "Process data lazily, the pattern behind streaming files and LLM token streams.",
      "concepts": ["iteration protocol", "generator functions and yield", "generator expressions",
                   "yield from", "itertools (chain, islice, groupby)"],
      "outcomes": ["Stream a large CSV with a generator pipeline in constant memory"],
      "approach": "1. Fluent Python ch. 17.\n2. Build read → parse → filter → aggregate as generators over a 1 GB file."
    },
    {
      "title": "Errors, files and the standard library",
      "est_hours": 3,
      "description": "Robust scripts: exceptions, context managers, paths, JSON and logging.",
      "concepts": ["exception hierarchy", "try/except/else/finally", "custom exceptions", "context managers (with)",
                   "pathlib", "json", "logging"],
      "outcomes": ["Write a CLI that reads a folder of JSON files and logs bad ones without crashing"],
      "approach": "1. Official tutorial §7–8, 10–11.\n2. Build the CLI with argparse, pathlib and logging."
    },
    {
      "title": "Type hints and Pydantic",
      "est_hours": 3,
      "description": "Types that tools check and Pydantic enforces at runtime: standard in FastAPI and LLM tooling.",
      "concepts": ["annotations", "generics (list[int], dict[str, X])", "Optional and unions", "Protocol",
                   "mypy/pyright", "Pydantic models and validation"],
      "outcomes": ["Type a small module so pyright passes in strict mode", "Validate an API payload with Pydantic"],
      "approach": "1. Fluent Python ch. 8 and 15.\n2. Add types to your CLI and run pyright.\n3. Replace dataclasses with Pydantic where input is untrusted."
    },
    {
      "title": "Concurrency: asyncio and threads",
      "est_hours": 3,
      "description": "Run many slow I/O calls (APIs, LLMs) at once.",
      "concepts": ["the event loop", "async/await", "asyncio.gather and TaskGroup", "timeouts and cancellation",
                   "threads vs processes", "the GIL"],
      "outcomes": ["Call 20 URLs concurrently with httpx and a timeout, handling failures"],
      "approach": "1. Fluent Python ch. 19 and 21.\n2. Build the 20-URL fetcher, then add a semaphore limit."
    },
    {
      "title": "Packaging, environments and testing",
      "est_hours": 2,
      "description": "Ship code others can install and trust.",
      "concepts": ["virtual environments", "uv or pip", "pyproject.toml", "pytest", "fixtures", "parametrize"],
      "outcomes": ["Package the CLI with pyproject.toml and cover it with pytest"],
      "approach": "1. Set up the CLI as a uv project.\n2. Write 8 pytest tests, one parametrized."
    }
  ]
}
```

Notice: the guideline page and its timestamps stay as sources; the content is written out.

## Revising and deepening

- **Draft:** fetch the current roadmap with `get_goal_tree(detail=true)`, change it, and send
  the whole thing to `draft_roadmap(goal_id=…)`.
- **Active:** propose. To deepen a thin topic, `edit_topic` with `concepts`, `outcomes`,
  `approach` (and `description`), or `add_topic` with `parent_topic_id` to add subtopics.
  Keep each proposal small and say why, pointing at the learner's logs where you can.
- **Old roadmaps from before this rule** may have thin topics. When you notice one, offer a
  "deepen" proposal for it.

## Checklist before showing a draft

- [ ] Every module has a milestone the learner builds or does.
- [ ] No topic is a pointer ("see page X"); every hour-carrying topic has 3+ concepts, outcomes and an approach.
- [ ] No leaf is over 2 h; broad subjects are split into subtopics.
- [ ] Order follows prerequisites.
- [ ] The total hours fit `hours_per_week` × weeks to the target date, or you said they don't.
- [ ] Sources cite sections, not just whole resources.
- [ ] `gaps` is empty.
