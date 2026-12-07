"""Demo data: ``learning-tracker demo`` fills the tracker with a realistic goal to explore.

Everything goes through the MCP tools, exactly as an agent would call them, so the rules,
the change log and the dashboard behave as in real use. Only the goal's start date is moved
back afterwards, so the Progress screen has three weeks of history.
"""

from datetime import date, timedelta
from typing import Any

import anyio
from mcp import Client
from sqlmodel import col, select

from .db import session_scope
from .mcp_server import build_server
from .models import Goal, GoalVersion

DEMO_GOAL = "Demo: AI engineer foundations"
DEMO_DRAFT = "Demo: Kubernetes basics"
START_DAYS_AGO = 21


def _t(title: str, hours: float, description: str, concepts: list[str], outcomes: list[str], approach: str) -> dict:
    return {
        "title": title,
        "est_hours": hours,
        "description": description,
        "concepts": concepts,
        "outcomes": outcomes,
        "approach": approach,
    }


GUIDELINE = """\
# AI engineer guideline

A study path from Python to shipping LLM applications.

## DEV-01 · Python for engineers

The iScale 02:12:51–05:38:40; Fluent Python (2nd ed.) or the official Python tutorial.

## DEV-02 · Web APIs

FastAPI tutorial (user guide), SQLModel docs, HTTP basics on MDN.

## LLM-01 · LLM application basics

Provider API docs, a prompt-engineering guide, an embeddings and vector search primer,
a RAG walkthrough, and an evaluation guide.
"""


def _roadmap(guide_id: int) -> list[dict[str, Any]]:
    def src(section: int, note: str) -> list[dict[str, Any]]:
        return [{"resource_id": guide_id, "section": section, "note": note}]

    python = [
        _t(
            "Core syntax and built-in types",
            4,
            "The everyday language: names, control flow and the four collection types.",
            [
                "variables are references",
                "int, float, str, bytes",
                "list, tuple, dict, set and when to use each",
                "slicing",
                "comprehensions",
                "truthiness",
                "f-strings",
            ],
            [
                "Solve 10 small exercises using the right collection for each",
                "Rewrite loops as comprehensions where it reads better",
            ],
            "1. Watch The iScale 02:12:51–03:10:00.\n2. Official tutorial §3–5.\n"
            "3. Do 10 exercises: word counts, de-duplication, grouping.",
        ),
        _t(
            "Functions, scope and closures",
            3,
            "Functions as values: the basis of decorators, callbacks and pipelines.",
            [
                "positional, keyword, *args, **kwargs",
                "the mutable default argument pitfall",
                "LEGB scope",
                "closures",
                "first-class functions",
                "decorators",
            ],
            ["Write a @timer and a @retry decorator", "Explain the mutable default argument bug"],
            "1. Fluent Python ch. 7 and 9.\n2. Build @timer, then @retry(times=3).\n"
            "3. Write the default-argument pitfall into your notes.",
        ),
        _t(
            "The data model and OOP",
            5,
            "How classes plug into Python's syntax, and dataclasses for plain data.",
            [
                "classes and instances",
                "dunder methods",
                "__repr__ vs __str__",
                "properties",
                "inheritance vs composition",
                "dataclasses",
                "hashability",
            ],
            ["Build a Vector class supporting +, abs(), == and repr", "Model a JSON payload with dataclasses"],
            "1. Fluent Python ch. 1, 5 and 11.\n2. Build Vector.\n3. Re-model a JSON payload as dataclasses.",
        ),
        _t(
            "Iterators, generators and itertools",
            3,
            "Process data lazily: the pattern behind streaming files and LLM token streams.",
            [
                "the iteration protocol",
                "generator functions and yield",
                "generator expressions",
                "yield from",
                "itertools: chain, islice, groupby",
            ],
            ["Stream a large CSV through a generator pipeline in constant memory"],
            "1. Fluent Python ch. 17.\n2. Build read → parse → filter → aggregate as generators over a big file.",
        ),
        _t(
            "Errors, files and the standard library",
            3,
            "Robust scripts: exceptions, context managers, paths, JSON and logging.",
            [
                "the exception hierarchy",
                "try / except / else / finally",
                "custom exceptions",
                "context managers",
                "pathlib",
                "json",
                "logging",
            ],
            ["Write a CLI that reads a folder of JSON files and logs bad ones without crashing"],
            "1. Official tutorial §7–8 and 10–11.\n2. Build the CLI with argparse, pathlib and logging.",
        ),
        _t(
            "Type hints and Pydantic",
            3,
            "Types that tools check and Pydantic enforces at runtime: standard in FastAPI and LLM tooling.",
            [
                "annotations",
                "generics such as list[int]",
                "Optional and unions",
                "Protocol",
                "pyright or mypy",
                "Pydantic models and validation",
            ],
            ["Type a module so pyright passes in strict mode", "Validate an API payload with Pydantic"],
            "1. Fluent Python ch. 8 and 15.\n2. Add types to your CLI and run pyright.\n"
            "3. Use Pydantic where input is untrusted.",
        ),
        _t(
            "Concurrency with asyncio",
            3,
            "Run many slow I/O calls (APIs, LLMs) at once.",
            [
                "the event loop",
                "async and await",
                "asyncio.gather and TaskGroup",
                "timeouts and cancellation",
                "threads vs processes",
                "the GIL",
            ],
            ["Call 20 URLs concurrently with httpx and a timeout, handling failures"],
            "1. Fluent Python ch. 19 and 21.\n2. Build the 20-URL fetcher, then add a semaphore limit.",
        ),
        _t(
            "Packaging, environments and testing",
            2,
            "Ship code others can install and trust.",
            ["virtual environments", "uv", "pyproject.toml", "pytest", "fixtures", "parametrize"],
            ["Package the CLI with pyproject.toml and cover it with pytest"],
            "1. Set the CLI up as a uv project.\n2. Write 8 pytest tests, one of them parametrized.",
        ),
    ]
    apis = [
        _t(
            "HTTP and REST basics",
            3,
            "What actually travels between a client and your API.",
            [
                "methods and idempotency",
                "status codes",
                "headers and content types",
                "JSON bodies",
                "resource-oriented URLs",
                "curl and httpie",
            ],
            ["Explain which status code fits each of 8 situations", "Call a public API from the terminal"],
            "1. MDN: An overview of HTTP.\n2. Call a public API with curl: GET, POST, error cases.",
        ),
        _t(
            "FastAPI routes and Pydantic models",
            5,
            "Build typed endpoints with validation and automatic docs.",
            [
                "path and query parameters",
                "request bodies with Pydantic",
                "response models",
                "dependency injection",
                "OpenAPI docs",
                "error handling",
            ],
            ["Build a notes API with list, create, update and delete"],
            "1. FastAPI tutorial: first steps to dependencies.\n2. Build the notes API in memory.",
        ),
        _t(
            "Databases with SQLModel",
            4,
            "Persist data with an ORM and migrations.",
            ["tables and models", "sessions", "queries and filters", "relationships", "migrations with Alembic"],
            ["Move the notes API onto SQLite with a migration"],
            "1. SQLModel tutorial: create, read, update, delete.\n2. Add Alembic and one migration.",
        ),
        _t(
            "Auth, testing and deployment",
            4,
            "Make the API safe to put online.",
            [
                "password hashing",
                "OAuth2 bearer tokens",
                "TestClient",
                "environment settings",
                "Docker image",
                "health checks",
            ],
            ["Protect the API with tokens and deploy it in a container"],
            "1. FastAPI security tutorial.\n2. Write tests with TestClient.\n3. Build a Docker image and run it.",
        ),
    ]
    llm = [
        _t(
            "Calling LLM APIs",
            3,
            "Send messages, stream replies and handle errors and limits.",
            [
                "messages and roles",
                "tokens and context windows",
                "temperature",
                "streaming",
                "rate limits and retries",
                "cost",
            ],
            ["Build a CLI chat that streams replies and retries on rate limits"],
            "1. Read your provider's quickstart.\n2. Build the streaming CLI with retries.",
        ),
        _t(
            "Prompt design",
            3,
            "Get reliable, structured output.",
            [
                "system prompts",
                "few-shot examples",
                "structured output with JSON schemas",
                "tool use",
                "prompt injection",
            ],
            ["Extract fields from 20 messy emails into validated JSON"],
            "1. Read a prompt-engineering guide.\n2. Build the extractor and measure how many pass validation.",
        ),
        _t(
            "Embeddings and vector search",
            4,
            "Find text by meaning, the base of retrieval.",
            ["embeddings", "cosine similarity", "chunking", "vector indexes", "metadata filters"],
            ["Search your own notes by meaning and explain why a result matched"],
            "1. Read an embeddings primer.\n2. Embed your notes and build a search function.",
        ),
        _t(
            "A RAG pipeline",
            5,
            "Answer questions from your own documents with citations.",
            ["retrieve, then generate", "chunk size and overlap", "re-ranking", "citations", "failure modes"],
            ["Build a chatbot that answers from your notes and cites the sheet it used"],
            "1. Follow a RAG walkthrough.\n2. Build it over your notes, with citations.",
        ),
        _t(
            "Evaluating LLM apps",
            3,
            "Know whether a change made the app better.",
            ["test sets", "LLM-as-judge", "regression checks", "latency and cost tracking"],
            ["Score your RAG bot on 25 questions before and after a change"],
            "1. Read an evaluation guide.\n2. Write 25 questions with expected answers and score the bot.",
        ),
    ]
    return [
        {
            "title": "Python for engineers",
            "milestone": "Package a typed, tested CLI that streams and validates data",
            "guide_md": "Idiomatic, typed, testable Python: the base for every later module. "
            "Follow the subtopics in order; each ends with a small build.",
            "topics": [
                {
                    "title": "Idiomatic Python",
                    "est_hours": 26,
                    "description": "Write idiomatic, typed, testable Python.",
                    "sources": src(1, "DEV-01 in the guideline"),
                    "subtopics": python,
                }
            ],
        },
        {
            "title": "Web APIs",
            "milestone": "Deploy a tested CRUD API with token auth in a container",
            "guide_md": "Turn Python into a service other programs can call.",
            "topics": [t | {"sources": src(2, "DEV-02")} for t in apis],
        },
        {
            "title": "LLM application basics",
            "milestone": "A RAG chatbot over your notes, with an evaluation score",
            "guide_md": "Call models, shape their output, and ground them in your own documents.",
            "topics": [t | {"sources": src(3, "LLM-01")} for t in llm],
        },
    ]


# days ago, hours, the learner's words, [(subtopic title, level, evidence kind)]
LOGS: list[tuple[int, float, str, list[tuple[str, int, str]]]] = [
    (
        20,
        1.5,
        "Watched The iScale from 2:12 to 3:10 on syntax and collections.",
        [("Core syntax and built-in types", 1, "watch")],
    ),
    (
        19,
        1.0,
        "Did 10 exercises on lists, dicts and sets. Grouping with dict.setdefault finally clicked.",
        [("Core syntax and built-in types", 2, "exercise")],
    ),
    (
        17,
        2.0,
        "Read Fluent Python ch. 7 on functions as objects, then ch. 9 on decorators.",
        [("Functions, scope and closures", 1, "read")],
    ),
    (
        16,
        1.5,
        "Wrote @timer and @retry decorators. Hit the mutable default argument bug myself.",
        [("Functions, scope and closures", 2, "code")],
    ),
    (
        14,
        2.0,
        "Read Fluent Python ch. 1 on the data model and started the Vector class.",
        [("The data model and OOP", 1, "read")],
    ),
    (13, 1.0, "Finished Vector with +, abs and ==. Made it hashable.", [("The data model and OOP", 2, "code")]),
    (
        12,
        1.5,
        "Read about generators and the iteration protocol, ch. 17.",
        [("Iterators, generators and itertools", 1, "read")],
    ),
    (
        10,
        2.0,
        "Built a generator pipeline over a 2 GB CSV log file: constant memory, about 40 s.",
        [("Iterators, generators and itertools", 2, "code")],
    ),
    (9, 1.0, "Tutorial chapters on errors and files.", [("Errors, files and the standard library", 1, "read")]),
    (
        7,
        2.5,
        "Built the JSON folder CLI with argparse, pathlib and logging. It skips bad files and logs them.",
        [("Errors, files and the standard library", 3, "project")],
    ),
    (
        6,
        1.0,
        "Read Fluent Python ch. 8 on type hints.",
        [("Type hints and Pydantic", 1, "read")],
    ),
    (
        5,
        1.5,
        "Added types to the CLI and ran pyright in strict mode; it found three bugs.",
        [("Type hints and Pydantic", 2, "code")],
    ),
    (3, 1.0, "Watched an intro to asyncio and the event loop.", [("Concurrency with asyncio", 1, "watch")]),
    (
        2,
        2.0,
        "Read the MDN HTTP overview and called the GitHub API with curl, including error cases.",
        [("HTTP and REST basics", 1, "exercise")],
    ),
    (
        1,
        1.5,
        "Packaged the CLI with uv and pyproject, wrote 6 pytest tests.",
        [("Packaging, environments and testing", 1, "code")],
    ),
]

NOTE = """\
# The data model and OOP

Python calls special ("dunder") methods for you, so your objects work with built-in syntax:
`len(x)` calls `x.__len__()`, `a + b` calls `a.__add__(b)`.

## Key concepts

- **`__repr__` vs `__str__`**: `repr` is for developers (unambiguous), `str` for users.
- **Hashability**: an object can be a dict key only if its hash never changes, so mutable
  objects (lists) are not hashable.
- **Composition over inheritance**: hold a list rather than subclassing it.

## Worked example

```python
from math import hypot


class Vector:
    def __init__(self, x: float = 0, y: float = 0) -> None:
        self.x, self.y = x, y

    def __repr__(self) -> str:
        return f"Vector({self.x!r}, {self.y!r})"

    def __abs__(self) -> float:
        return hypot(self.x, self.y)

    def __add__(self, other: "Vector") -> "Vector":
        return Vector(self.x + other.x, self.y + other.y)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Vector) and (self.x, self.y) == (other.x, other.y)

    def __hash__(self) -> int:
        return hash((self.x, self.y))
```

## How Python finds `a + b`

```mermaid
flowchart LR
    A["a + b"] --> B{"a.__add__(b)"}
    B -- returns a value --> R[result]
    B -- NotImplemented --> C{"b.__radd__(a)"}
    C -- returns a value --> R
    C -- NotImplemented --> E[TypeError]
```

## Common mistakes

- Defining `__eq__` without `__hash__` makes instances unhashable.
- Returning `False` instead of `NotImplemented` from `__eq__` for other types.
"""


def _data(result: Any) -> Any:
    if result.is_error:
        raise RuntimeError(" ".join(getattr(c, "text", "") for c in result.content))
    data = result.structured_content
    return data.get("result", data) if isinstance(data, dict) else data


async def _seed(_reset: bool) -> dict[str, Any]:
    async with Client(build_server()) as client:

        async def call(tool: str, args: dict[str, Any] | None = None) -> Any:
            return _data(await client.call_tool(tool, args or {}))

        overview = await call("get_overview")
        existing = [g for g in overview["goals"] if g["title"] in (DEMO_GOAL, DEMO_DRAFT)]
        for g in existing:
            await call("delete_goal", {"goal_id": g["id"], "confirm_title": g["title"], "learner_confirmed": True})
        today = date.fromisoformat(overview["today"])

        guide = await call("add_text_resource", {"title": "AI engineer guideline (demo)", "text": GUIDELINE})
        draft = await call(
            "draft_roadmap",
            {
                "title": DEMO_GOAL,
                "description": "From Python to shipping LLM applications, about 8 hours a week.",
                "target_date": (today + timedelta(days=70)).isoformat(),
                "hours_per_week": 8,
                "resource_ids": [guide["id"]],
                "modules": _roadmap(guide["id"]),
            },
        )
        if draft["gaps"]:
            raise RuntimeError("Demo roadmap has gaps: " + "; ".join(draft["gaps"]))
        goal_id = draft["goal_id"]
        await call("activate_goal", {"goal_id": goal_id, "learner_approved": True})

        tree = await call("get_goal_tree", {"goal_id": goal_id})
        ids: dict[str, int] = {}
        for m in tree["modules"]:
            for t in m["topics"]:
                ids[t["title"]] = t["id"]
                for st in t["subtopics"]:
                    ids[st["title"]] = st["id"]

        for days_ago, hours, text, matches in LOGS:
            await call(
                "submit_log",
                {
                    "goal_id": goal_id,
                    "raw_text": text,
                    "hours": hours,
                    "day": (today - timedelta(days=days_ago)).isoformat(),
                    "matches": [
                        {
                            "topic_id": ids[title],
                            "level": level,
                            "confidence": 0.85,
                            "evidence": text,
                            "evidence_kind": kind,
                        }
                        for title, level, kind in matches
                    ],
                },
            )

        plan = await call(
            "create_daily_plan",
            {
                "goal_id": goal_id,
                "hours": 2,
                "mode": "mixed",
                "window": "19:00-21:00",
                "summary": "Finish asyncio basics, then start Pydantic validation.",
                "blocks": [
                    {
                        "title": "Read Fluent Python ch. 19: asyncio basics",
                        "minutes": 45,
                        "mode": "learn",
                        "topic_id": ids["Concurrency with asyncio"],
                        "deliverable": "Explain gather vs TaskGroup in two sentences",
                        "start": "19:00",
                        "reason": "Introduced 3 days ago",
                        "steps": [
                            "Re-read how the event loop runs coroutines: a coroutine runs until it awaits, "
                            "then the loop runs another",
                            "Compare `asyncio.gather` and `asyncio.TaskGroup`: how each reports a failure",
                            "Run the chapter's spinner example and change the sleep to see the loop switch",
                            "Write the gather vs TaskGroup answer in your notes",
                        ],
                        "sources": [
                            {"title": "Fluent Python (2nd ed.), ch. 19 and 21", "note": "§ 'Asynchronous programming'"},
                            {
                                "title": "Python docs: Coroutines and tasks",
                                "url": "https://docs.python.org/3/library/asyncio-task.html",
                                "note": "Running tasks concurrently; Task groups",
                            },
                        ],
                    },
                    {
                        "title": "Build the 20-URL fetcher with httpx",
                        "minutes": 50,
                        "mode": "code",
                        "topic_id": ids["Concurrency with asyncio"],
                        "deliverable": "20 URLs fetched concurrently with a 5 s timeout",
                        "start": "19:50",
                        "reason": "Practice makes it stick",
                        "steps": [
                            "Create a list of 20 URLs (mix in two that time out and one 404)",
                            "Fetch them with `httpx.AsyncClient` inside a `TaskGroup`, with a 5 s timeout each",
                            "Limit concurrency to 5 with an `asyncio.Semaphore`",
                            "Print a summary: OK, timed out, HTTP errors, and the total time",
                        ],
                        "sources": [
                            {
                                "title": "HTTPX: Async support",
                                "url": "https://www.python-httpx.org/async/",
                            }
                        ],
                    },
                    {
                        "title": "Validate a payload with Pydantic",
                        "minutes": 25,
                        "mode": "practice",
                        "topic_id": ids["Type hints and Pydantic"],
                        "deliverable": "A model that rejects 3 bad payloads with clear errors",
                        "start": "20:40",
                        "reason": "Next step in typing",
                        "steps": [
                            "Model a sign-up payload with Pydantic: email, age 13-120, a tags list",
                            "Feed it three bad payloads and read the error messages",
                            "Add one custom validator and a field description",
                        ],
                        "sources": [
                            {
                                "title": "Pydantic docs: Models",
                                "url": "https://docs.pydantic.dev/latest/concepts/models/",
                            }
                        ],
                    },
                ],
            },
        )
        await call("update_plan_block", {"block_id": plan["blocks"][0]["id"], "status": "done"})
        await call("upsert_note_sheet", {"topic_id": ids["The data model and OOP"], "markdown": NOTE})

        python_module = tree["modules"][0]["id"]
        await call(
            "propose_goal_change",
            {
                "goal_id": goal_id,
                "title": "Add profiling and performance",
                "reason": "Your CSV pipeline took 40 s (log on day 10). Profiling shows where the time goes.",
                "kind": "new",
                "source": "demo",
                "changes": [
                    {
                        "op": "add_topic",
                        "module_id": python_module,
                        "parent_topic_id": ids["Idiomatic Python"],
                        "topic": _t(
                            "Profiling and performance",
                            2,
                            "Find and fix the slow parts of a program.",
                            [
                                "cProfile and pstats",
                                "timeit",
                                "line profilers",
                                "big-O of built-in types",
                                "vectorising with NumPy",
                            ],
                            ["Halve the run time of your CSV pipeline and show the profile before and after"],
                            "1. Profile the CSV pipeline with cProfile.\n2. Fix the top two hot spots.\n"
                            "3. Compare timings.",
                        ),
                    }
                ],
            },
        )

        draft2 = await call(
            "draft_roadmap",
            {
                "title": DEMO_DRAFT,
                "description": "A small draft to try approving, changing or deleting.",
                "hours_per_week": 4,
                "modules": [
                    {
                        "title": "Kubernetes core",
                        "milestone": "Run a two-service app on a local cluster",
                        "topics": [
                            _t(
                                "Pods and deployments",
                                4,
                                "The units Kubernetes schedules and keeps running.",
                                ["pods", "ReplicaSets", "Deployments and rollouts", "labels and selectors"],
                                ["Roll out and roll back a Deployment on kind or minikube"],
                                "1. Install kind.\n2. Deploy nginx, scale it, roll out a new image and roll back.",
                            ),
                            _t(
                                "Services and networking",
                                3,
                                "Give pods stable names and expose them.",
                                ["ClusterIP, NodePort, LoadBalancer", "DNS inside the cluster", "Ingress"],
                                ["Expose the app through an Ingress"],
                                "1. Add a Service per Deployment.\n2. Install an ingress controller and route to both.",
                            ),
                        ],
                    }
                ],
            },
        )

    with session_scope() as s:  # move the goal's start back so pace has three weeks to measure
        goal = s.get(Goal, goal_id)
        assert goal is not None
        start = goal.created_at - timedelta(days=START_DAYS_AGO)
        goal.created_at = start
        s.add(goal)
        for v in s.exec(select(GoalVersion).where(GoalVersion.goal_id == goal_id)).all():
            v.created_at = start
            s.add(v)
    return {"goal_id": goal_id, "draft_id": draft2["goal_id"], "logs": len(LOGS)}


class DemoExists(RuntimeError):
    pass


def seed_demo(reset: bool = False) -> dict[str, Any]:
    """Add the demo goals. Raises DemoExists if they are there already, unless reset replaces them."""
    with session_scope() as s:
        there = s.exec(select(Goal).where(col(Goal.title).in_([DEMO_GOAL, DEMO_DRAFT]))).first()
    if there is not None and not reset:
        raise DemoExists("The demo goals are already there. Run with --reset to replace them.")
    return anyio.run(_seed, reset)
