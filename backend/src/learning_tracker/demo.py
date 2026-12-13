"""Demo data: ``learning-tracker demo`` fills the tracker with a realistic goal to explore.

Everything goes through the MCP tools, exactly as an agent would call them, so the rules,
the change log and the dashboard behave as in real use. Afterwards the goal's start, and the
focuses' dates, are moved back, so Progress and Now show three weeks of history.

The roadmap has the shape agents are asked for: module › section › optional subsection ›
atomic topic. Two focuses show the short-term loop: one finished and closed, one half done
(with a topic on its second round), and a third the agent suggested and the learner has not
started yet.
"""

from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import anyio
from mcp import Client
from sqlmodel import col, select

from .db import session_scope
from .mcp_server import build_server
from .models import Focus, FocusItem, Goal, GoalVersion, MasteryEvent

DEMO_GOAL = "Demo: AI engineer foundations"
DEMO_DRAFT = "Demo: Kubernetes basics"
START_DAYS_AGO = 21

# An atomic topic: title, hours, what it is, concepts ("; "-separated), what you can do after, how to learn it.
Row = tuple[str, float, str, str, str, str]


def _t(row: Row, source: dict[str, Any] | None = None) -> dict[str, Any]:
    title, hours, description, concepts, outcome, approach = row
    out: dict[str, Any] = {
        "title": title,
        "est_hours": hours,
        "description": description,
        "concepts": [c.strip() for c in concepts.split(";")],
        "outcomes": [outcome],
        "approach": approach,
    }
    if source:
        out["sources"] = [source]
    return out


def _section(title: str, description: str, rows: list[Row], source: dict[str, Any] | None = None, **more: Any) -> dict:
    return {"title": title, "description": description, "topics": [_t(r, source) for r in rows], **more}


GUIDELINE = """\
# AI engineer guideline

A study path from Python to shipping LLM applications.

## DEV-01 · Python for backend

The iScale 02:12:51–05:38:40; Fluent Python (2nd ed.) or the official Python tutorial.

## DEV-02 · Web APIs

FastAPI tutorial (user guide), SQLModel docs, HTTP basics on MDN.

## LLM-01 · LLM application basics

Provider API docs, a prompt-engineering guide, an embeddings and vector search primer,
a RAG walkthrough, and an evaluation guide.
"""

CORE: list[Row] = [
    (
        "Built-in types and collections",
        1,
        "The four collection types and when each fits.",
        "list, tuple, dict, set; mutability; slicing; truthiness",
        "Pick the right collection for 5 small exercises and say why",
        "1. Official tutorial §3 and §5.\n2. Solve word count, de-duplication and grouping with the right type.",
    ),
    (
        "Control flow and comprehensions",
        1,
        "Loops, conditions and the comprehension forms that replace most loops.",
        "for and while; enumerate and zip; list, dict and set comprehensions; when a loop reads better",
        "Rewrite 5 loops as comprehensions and keep the ones that read better as loops",
        "1. Tutorial §4 and §5.1.3.\n2. Convert loops from your own scripts, then compare.",
    ),
    (
        "Functions and arguments",
        1,
        "Every way to pass arguments, and the pitfall everyone hits once.",
        "positional and keyword; *args and **kwargs; keyword-only; the mutable default argument",
        "Explain the mutable default argument bug with a 4-line example",
        "1. Fluent Python ch. 7.\n2. Write a function with every argument kind and call it 6 ways.",
    ),
    (
        "Scope and closures",
        1,
        "How Python finds a name, and functions that remember their surroundings.",
        "LEGB rule; nonlocal; closures; late binding in loops",
        "Build a counter with a closure and fix a late-binding bug",
        "1. Fluent Python ch. 9, first half.\n2. Write make_counter(), then break and fix the loop-lambda bug.",
    ),
    (
        "Decorators",
        1.5,
        "Wrap a function to add behaviour: the basis of FastAPI routes and pytest fixtures.",
        "functions as values; wrapper functions; functools.wraps; decorators with arguments",
        "Write a @timer and a @retry(times=3) decorator",
        "1. Fluent Python ch. 9, second half.\n2. Build @timer, then @retry with arguments.",
    ),
]

OOP: list[Row] = [
    (
        "Classes and instances",
        1,
        "Bundle data with the functions that work on it.",
        "class statement; instances; attributes; self",
        "Model a bank account as a class with deposit and withdraw",
        "1. Tutorial §9.3.\n2. Build the account, then make two and show they are separate.",
    ),
    (
        "Constructors and __init__",
        0.5,
        "Set up a new object: what __init__ does and what __new__ is for.",
        "__init__; default values; validation in the constructor; __new__ (briefly)",
        "Reject a negative opening balance in the constructor",
        "1. Tutorial §9.3.2.\n2. Add checks to the account's __init__ and test them.",
    ),
    (
        "Instance, class and static methods",
        1,
        "Three kinds of method and when each one fits.",
        "self vs cls; @classmethod as an alternative constructor; @staticmethod",
        "Add Account.from_csv_row() as a classmethod",
        "1. Fluent Python ch. 11 §'classmethod versus staticmethod'.\n2. Add the classmethod and a static helper.",
    ),
    (
        "Inheritance and super()",
        1,
        "Reuse a class by extending it, and call the parent's version.",
        "subclasses; overriding; super(); the method resolution order",
        "Build SavingsAccount that adds interest and calls super().__init__",
        "1. Tutorial §9.5.\n2. Subclass the account, then print SavingsAccount.__mro__.",
    ),
    (
        "Composition over inheritance",
        0.5,
        "Hold an object instead of becoming one: simpler and easier to change.",
        "has-a vs is-a; delegation; why subclassing list goes wrong",
        "Rewrite a list subclass as a class that holds a list",
        "1. Fluent Python ch. 14 §'Subclassing built-in types is tricky'.\n2. Do the rewrite.",
    ),
]

DATA_MODEL: list[Row] = [
    (
        "Dunder methods",
        1,
        "Special methods let your objects work with len(), +, == and for loops.",
        "__len__; __add__ and __radd__; __eq__ and __hash__; NotImplemented",
        "Build a Vector class supporting +, abs() and ==",
        "1. Fluent Python ch. 1.\n2. Build Vector, then make it hashable.",
    ),
    (
        "__repr__ vs __str__",
        0.5,
        "Two ways to show an object: one for developers, one for users.",
        "repr is unambiguous; str is readable; !r in f-strings; the default repr",
        "Give Vector a repr that could rebuild it",
        "1. Fluent Python ch. 1 §'String representation'.\n2. Add both to Vector and print each in a list.",
    ),
    (
        "Properties",
        0.5,
        "Computed and checked attributes that still look like plain ones.",
        "@property; setters; read-only attributes; when a method is clearer",
        "Make Account.balance read-only with a property",
        "1. Fluent Python ch. 22 §'Using a property for attribute validation'.\n2. Refactor the account.",
    ),
    (
        "Dataclasses",
        1,
        "Plain data classes without writing __init__, __repr__ and __eq__ by hand.",
        "@dataclass; field(default_factory=...); frozen; order",
        "Re-model a JSON payload as nested dataclasses",
        "1. Fluent Python ch. 5.\n2. Turn a JSON order payload into dataclasses.",
    ),
]

ROBUST: list[Row] = [
    (
        "Exceptions",
        1,
        "Handle what can go wrong without hiding bugs.",
        "the exception hierarchy; try / except / else / finally; custom exceptions; raise from",
        "Write a parser that raises a custom error with the bad line number",
        "1. Tutorial §8.\n2. Parse a CSV and raise ParseError(line=...) on bad rows.",
    ),
    (
        "Context managers",
        1,
        "Set up and always clean up: files, locks, connections.",
        "with; __enter__ and __exit__; contextlib.contextmanager; suppress",
        "Write a timer context manager both ways",
        "1. Fluent Python ch. 18 §'Context managers'.\n2. Build it as a class, then with @contextmanager.",
    ),
    (
        "pathlib and json",
        1,
        "Read and write files and JSON the modern way.",
        "Path; glob; read_text and write_text; json.load and json.dumps",
        "Read every JSON file in a folder and report the bad ones",
        "1. pathlib docs: basic use.\n2. Build the folder reader with logging for bad files.",
    ),
    (
        "Type hints",
        1.5,
        "Types that pyright checks: fewer bugs, better editor help.",
        "annotations; list[int] and dict[str, int]; Optional and unions; Protocol",
        "Type the folder reader so pyright passes in strict mode",
        "1. Fluent Python ch. 8.\n2. Add types, run pyright --strict, fix every error.",
    ),
    (
        "Pydantic validation",
        1.5,
        "Check untrusted input at runtime: standard in FastAPI and LLM tooling.",
        "BaseModel; field types and constraints; ValidationError; model_dump",
        "Validate an API payload and show 3 clear error messages",
        "1. Pydantic docs: Models.\n2. Validate the order payload; feed it 3 bad versions.",
    ),
]

ASYNC: list[Row] = [
    (
        "Iterators and generators",
        1.5,
        "Process data lazily: the pattern behind streaming files and LLM tokens.",
        "the iteration protocol; yield; generator expressions; yield from",
        "Stream a large CSV through a generator pipeline in constant memory",
        "1. Fluent Python ch. 17.\n2. Build read → parse → filter → sum as generators.",
    ),
    (
        "The asyncio event loop",
        1,
        "One thread, many waits: how async code runs.",
        "coroutines; await; the event loop; blocking calls",
        "Explain why time.sleep blocks an async program and asyncio.sleep does not",
        "1. Fluent Python ch. 19 §'Asynchronous programming'.\n2. Run the spinner example both ways.",
    ),
    (
        "gather and TaskGroup",
        1,
        "Run many calls at once and collect results and errors.",
        "asyncio.gather; TaskGroup; return_exceptions; semaphores",
        "Fetch 20 URLs concurrently with httpx, at most 5 at a time",
        "1. Python docs: Coroutines and tasks.\n2. Build the fetcher, then add a semaphore.",
    ),
    (
        "Timeouts and cancellation",
        1,
        "Stop waiting on slow calls without leaking tasks.",
        "asyncio.timeout; CancelledError; cleanup in finally",
        "Give the fetcher a 5 s timeout per URL and report which ones timed out",
        "1. Python docs: Timeouts.\n2. Add timeouts to the fetcher and test with a slow URL.",
    ),
]

SHIPPING: list[Row] = [
    (
        "uv and pyproject.toml",
        1,
        "One file describes the project; uv installs and runs it.",
        "virtual environments; pyproject.toml; uv add and uv run; lock files",
        "Turn the folder reader into a uv project with a console script",
        "1. uv docs: Projects.\n2. uv init, add dependencies, define the script entry point.",
    ),
    (
        "pytest basics",
        1,
        "Tests you run in a second, every time you change code.",
        "test discovery; assert rewriting; pytest.raises; running one test",
        "Write 5 tests for the parser, one of them for a bad row",
        "1. pytest docs: Get started.\n2. Write the tests and make one fail on purpose.",
    ),
    (
        "Fixtures and parametrize",
        1,
        "Share setup between tests and run one test over many inputs.",
        "fixtures; tmp_path; scope; @pytest.mark.parametrize",
        "Cover 8 parser cases with one parametrized test and a tmp_path fixture",
        "1. pytest docs: fixtures, parametrize.\n2. Replace copy-pasted tests with one parametrized test.",
    ),
]

HTTP: list[Row] = [
    (
        "HTTP methods and status codes",
        1,
        "What a request asks for and what the answer means.",
        "GET, POST, PUT, PATCH, DELETE; idempotency; 2xx, 4xx, 5xx",
        "Say which status code fits each of 8 situations",
        "1. MDN: An overview of HTTP.\n2. Call a public API with curl: success and error cases.",
    ),
    (
        "Headers and JSON bodies",
        0.5,
        "The metadata and payload that travel with each request.",
        "Content-Type; Authorization; Accept; JSON bodies",
        "Send a JSON POST with curl and read the response headers",
        "1. MDN: HTTP headers.\n2. Repeat the POST with httpie and compare.",
    ),
]

FASTAPI: list[Row] = [
    (
        "Routes and path parameters",
        1,
        "Map URLs to Python functions.",
        "path operations; path and query parameters; automatic docs",
        "Build GET /notes and GET /notes/{id}",
        "1. FastAPI tutorial: First steps, Path parameters.\n2. Build both routes and open /docs.",
    ),
    (
        "Request and response models",
        1,
        "Pydantic models shape what goes in and out of an API.",
        "request bodies; response_model; status_code; validation errors",
        "Add POST /notes that rejects an empty title",
        "1. FastAPI tutorial: Request body, Response model.\n2. Add create and update.",
    ),
    (
        "Dependency injection",
        1,
        "Share sessions, settings and auth between routes.",
        "Depends; yield dependencies; overriding dependencies in tests",
        "Inject a fake store in tests with dependency_overrides",
        "1. FastAPI tutorial: Dependencies.\n2. Move the store behind a dependency and override it.",
    ),
]

PERSIST: list[Row] = [
    (
        "SQLModel tables",
        1,
        "Python classes that are database tables and Pydantic models at once.",
        "table=True; primary keys; Field; relationships",
        "Define Note and Tag tables with a link table",
        "1. SQLModel tutorial: Create a table.\n2. Define the tables and create them in SQLite.",
    ),
    (
        "Sessions and queries",
        1,
        "Read and write rows safely.",
        "Session; select and where; commit and refresh; N+1 queries",
        "Move the notes API onto SQLite",
        "1. SQLModel tutorial: Read data, Update.\n2. Replace the in-memory store.",
    ),
    (
        "Alembic migrations",
        1,
        "Change the schema without losing data.",
        "revisions; autogenerate; upgrade and downgrade; server defaults",
        "Add a 'pinned' column with a migration that keeps old rows",
        "1. Alembic tutorial.\n2. Autogenerate, review and run the migration.",
    ),
]

SHIP_API: list[Row] = [
    (
        "Token authentication",
        1.5,
        "Let only signed-in clients call the API.",
        "bearer tokens; password hashing; OAuth2PasswordBearer; 401 vs 403",
        "Protect the notes routes with a token",
        "1. FastAPI tutorial: Security.\n2. Add login and protect the routes.",
    ),
    (
        "A Docker image for the API",
        1.5,
        "Package the API so it runs the same everywhere.",
        "Dockerfile; layers and caching; uvicorn; environment variables",
        "Run the API in a container and call it from the host",
        "1. Docker docs: Containerize a Python app.\n2. Build, run and curl it.",
    ),
]

CALLING: list[Row] = [
    (
        "Chat API and roles",
        1,
        "Send messages to a model and read the reply.",
        "system, user and assistant roles; temperature; max tokens; model choice",
        "Build a CLI that keeps a conversation going",
        "1. Provider API quickstart.\n2. Build the loop; print token usage per turn.",
    ),
    (
        "Streaming replies",
        1,
        "Show tokens as they arrive.",
        "server-sent events; stream=True; assembling deltas",
        "Make the CLI stream replies",
        "1. Provider docs: Streaming.\n2. Switch the CLI to streaming.",
    ),
    (
        "Retries and rate limits",
        1,
        "Survive 429s and timeouts.",
        "exponential backoff; jitter; retry-after; idempotent retries",
        "Add backoff that respects retry-after",
        "1. Provider docs: Errors and rate limits.\n2. Reuse your @retry decorator.",
    ),
]

STRUCTURED: list[Row] = [
    (
        "JSON output with a schema",
        1,
        "Ask the model for data, not prose.",
        "JSON mode; tool or function schemas; few-shot examples",
        "Extract name, date and amount from 10 emails as JSON",
        "1. Provider docs: Structured output.\n2. Run it on 10 emails.",
    ),
    (
        "Validating model output",
        1,
        "Model output is untrusted input: check it and ask again when it is wrong.",
        "Pydantic models; validation errors fed back; max attempts",
        "Get 20 of 20 emails into valid JSON with at most 2 retries each",
        "1. Pydantic docs: Validators.\n2. Add the validate-and-retry loop.",
    ),
]

RETRIEVAL: list[Row] = [
    (
        "Embeddings",
        1,
        "Turn text into vectors so similar meanings land close together.",
        "embedding models; cosine similarity; dimensions; cost",
        "Rank 20 sentences by similarity to a query",
        "1. An embeddings primer.\n2. Embed and rank; look at surprising results.",
    ),
    (
        "Chunking documents",
        1,
        "Split documents so each piece answers something on its own.",
        "chunk size; overlap; splitting on headings; metadata",
        "Chunk your notes and print 5 chunks to judge them",
        "1. A chunking guide.\n2. Try 3 sizes and compare.",
    ),
    (
        "Vector search",
        1,
        "Find the chunks closest to a question.",
        "vector indexes; top-k; metadata filters; hybrid search",
        "Search your notes by meaning and explain one result",
        "1. sqlite-vec or Chroma quickstart.\n2. Index the chunks and query them.",
    ),
    (
        "Answering with citations",
        2,
        "Retrieve, then generate an answer that cites where it came from.",
        "prompt with context; citations; 'I don't know'; failure modes",
        "Build a chatbot that answers from your notes and cites the sheet",
        "1. A RAG walkthrough.\n2. Wire search into the chat CLI.",
    ),
]

EVALS: list[Row] = [
    (
        "Test sets for LLM apps",
        1,
        "Fixed questions with known answers, so a change shows up as a number.",
        "golden sets; edge cases; regression checks",
        "Write 25 questions with expected answers for your bot",
        "1. An evaluation guide.\n2. Write the set from your own notes.",
    ),
    (
        "LLM-as-judge",
        1,
        "Use a model to grade answers, and check the grader.",
        "rubrics; pairwise comparison; judge agreement",
        "Score the bot before and after a change",
        "1. An LLM-as-judge guide.\n2. Grade, then spot-check 5 grades by hand.",
    ),
]


def _roadmap(guide_id: int) -> list[dict[str, Any]]:
    def src(section: int, note: str) -> dict[str, Any]:
        return {"resource_id": guide_id, "section": section, "note": note}

    py, web, llm = src(1, "DEV-01"), src(2, "DEV-02"), src(3, "LLM-01")
    return [
        {
            "title": "Python for backend",
            "milestone": "Package a typed, tested CLI that streams and validates data",
            "description": "Idiomatic, typed, testable Python: the base for every later module.",
            "sections": [
                _section("Core language", "The everyday language, and functions as values.", CORE, py),
                _section(
                    "Learn OOP",
                    "Classes, and how they plug into Python's syntax.",
                    OOP,
                    py,
                    subsections=[_section("The data model", "Special methods and plain data classes.", DATA_MODEL, py)],
                ),
                _section("Robust code", "Errors, files and types.", ROBUST, py),
                _section("Generators and async", "Lazy data and many slow calls at once.", ASYNC, py),
                _section("Packaging and testing", "Ship code others can install and trust.", SHIPPING, py),
            ],
        },
        {
            "title": "Web APIs",
            "milestone": "Deploy a tested CRUD API with token auth in a container",
            "description": "Turn Python into a service other programs can call.",
            "sections": [
                _section("HTTP", "What travels between a client and your API.", HTTP, web),
                _section("FastAPI", "Routes, models and dependencies.", FASTAPI, web),
                _section("Persistence", "Store data in SQLite with SQLModel.", PERSIST, web),
                _section("Auth and deployment", "Lock it down and ship it.", SHIP_API, web),
            ],
        },
        {
            "title": "LLM application basics",
            "milestone": "A RAG chatbot over your notes, with an evaluation score",
            "description": "Call models, shape their output, and ground them in your own documents.",
            "sections": [
                _section("Calling models", "The chat API, streaming and errors.", CALLING, llm),
                _section("Structured output", "Data you can trust from a model.", STRUCTURED, llm),
                _section("Retrieval", "Find the right context for a question.", RETRIEVAL, llm),
                _section("Evaluation", "Know whether a change made it better.", EVALS, llm),
            ],
        },
    ]


# days ago, hours, the learner's words, [(topic title, level, evidence kind)]
# Days 20–12 finish the "Core language" focus; days 10–1 get halfway through "Learn OOP".
LOGS: list[tuple[int, float, str, list[tuple[str, int, str]]]] = [
    (
        20,
        1.5,
        "Watched The iScale 02:12:51 to 03:10 on lists, dicts and sets.",
        [("Built-in types and collections", 1, "watch")],
    ),
    (
        19,
        1.5,
        "Did the word count and de-dup exercises with dict and set, then rewrote a few loops as comprehensions.",
        [("Built-in types and collections", 2, "exercise"), ("Control flow and comprehensions", 1, "code")],
    ),
    (
        17,
        1.0,
        "Fluent Python ch. 7 on arguments: *args, **kwargs, keyword-only.",
        [("Functions and arguments", 1, "read")],
    ),
    (
        16,
        1.5,
        "Hit the mutable default bug myself and fixed it. Built make_counter with a closure.",
        [("Functions and arguments", 2, "code"), ("Scope and closures", 1, "code")],
    ),
    (
        13,
        1.5,
        "Wrote @timer. Read about decorators with arguments but @retry is not working yet.",
        [("Decorators", 1, "code")],
    ),
    (
        11,
        1.0,
        "Tutorial chapter on exceptions. Started a CSV parser that raises its own error.",
        [("Exceptions", 1, "read")],
    ),
    (
        10,
        1.5,
        "Started OOP: a bank account class with deposit and withdraw, set up in __init__.",
        [("Classes and instances", 1, "code"), ("Constructors and __init__", 1, "code")],
    ),
    (
        9,
        1.0,
        "Made two accounts and checked they don't share state; added input checks.",
        [("Classes and instances", 2, "code")],
    ),
    (
        8,
        1.0,
        "Added Account.from_csv_row as a classmethod; still fuzzy on when a staticmethod is better.",
        [("Instance, class and static methods", 1, "code")],
    ),
    (
        6,
        1.0,
        "Fluent Python ch. 1 on the data model, and the repr vs str section.",
        [("Dunder methods", 1, "read"), ("__repr__ vs __str__", 1, "read")],
    ),
    (
        5,
        2.0,
        "Built Vector with +, abs and ==, made it hashable, and gave it a repr that rebuilds it.",
        [("Dunder methods", 2, "code"), ("__repr__ vs __str__", 2, "code")],
    ),
    (4, 1.5, "Came back to decorators: @retry(times=3) works now, with functools.wraps.", [("Decorators", 2, "code")]),
    (
        2,
        1.0,
        "Called a public API with curl: GET, POST and a few error cases.",
        [("HTTP methods and status codes", 1, "exercise")],
    ),
    (
        1,
        1.0,
        "The account's constructor now rejects a negative balance, with tests.",
        [("Constructors and __init__", 2, "code")],
    ),
]


NOTE = """\
# Dunder methods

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


QUIZ = [
    {
        "kind": "choice",
        "prompt": "What should `__add__` return when it cannot add the other operand?",
        "choices": ["`NotImplemented`", "`None`", "Raise `TypeError` itself"],
        "answer": "`NotImplemented`",
        "explanation": "Python then tries the other operand's `__radd__`, and raises TypeError only if that fails too.",
        "concept": "__add__ and __radd__",
    },
    {
        "kind": "choice",
        "prompt": "You define `__eq__` on a class. What happens to its instances in a set?",
        "choices": ["They stay hashable as before", "They become unhashable until you define `__hash__`"],
        "answer": "They become unhashable until you define `__hash__`",
        "explanation": "Defining `__eq__` sets `__hash__` to None, so equal objects can't hash differently.",
        "concept": "__eq__ and __hash__",
    },
    {
        "kind": "short",
        "prompt": "Why does `len(v)` work on your Vector without calling a method by name?",
        "answer": "len() calls the object's `__len__`; the special method is the hook the built-in uses.",
        "concept": "__len__",
    },
    {
        "kind": "short",
        "prompt": "How would you make `abs(Vector(3, 4))` return 5.0?",
        "answer": "Define `__abs__` to return `math.hypot(self.x, self.y)`.",
        "outcome": "Build a Vector class supporting +, abs() and ==",
    },
]


def _data(result: Any) -> Any:
    if result.is_error:
        raise RuntimeError(" ".join(getattr(c, "text", "") for c in result.content))
    data = result.structured_content
    return data.get("result", data) if isinstance(data, dict) else data


def _ids(tree: dict[str, Any]) -> dict[str, int]:
    """Every section and topic id by title (titles are unique in the demo)."""
    ids: dict[str, int] = {}

    def walk(nodes: list[dict[str, Any]]) -> None:
        for n in nodes:
            ids[n["title"]] = n["id"]
            walk(n.get("children", []))

    for m in tree["modules"]:
        ids[m["title"]] = m["id"]
        walk(m["topics"])
    return ids


TODAY_BLOCKS = [
    {
        "title": "Read about inheritance and super()",
        "minutes": 40,
        "mode": "learn",
        "topic": "Inheritance and super()",
        "deliverable": "Explain what super().__init__ does in two sentences",
        "start": "19:00",
        "reason": "Next up in your 'Learn OOP' focus",
        "steps": [
            "Read tutorial §9.5 on inheritance, then §9.5.1 on multiple inheritance",
            "Subclass your Account as SavingsAccount and call super().__init__",
            "Print SavingsAccount.__mro__ and say what each entry is",
        ],
        "sources": [
            {
                "title": "Python tutorial: Inheritance",
                "url": "https://docs.python.org/3/tutorial/classes.html#inheritance",
                "note": "§9.5",
            }
        ],
    },
    {
        "title": "Rewrite a list subclass with composition",
        "minutes": 35,
        "mode": "code",
        "topic": "Composition over inheritance",
        "deliverable": "A Playlist class that holds a list and passes 4 tests",
        "start": "19:45",
        "reason": "Pairs with inheritance: when not to subclass",
        "steps": [
            "Write Playlist(list) and watch append and + disagree",
            "Rewrite it to hold self._songs and delegate len and iteration",
            "Write 4 tests for the new version",
        ],
        "sources": [{"title": "Fluent Python (2nd ed.), ch. 14", "note": "§ 'Subclassing built-in types is tricky'"}],
    },
    {
        "title": "Make the balance a read-only property",
        "minutes": 25,
        "mode": "practice",
        "topic": "Properties",
        "deliverable": "account.balance = 5 raises AttributeError",
        "start": "20:25",
        "reason": "Small and close to the account code you already have",
        "steps": [
            "Rename the attribute to _balance",
            "Add a @property for balance with no setter",
            "Check that assignment fails and deposit still works",
        ],
        "sources": [
            {
                "title": "Python docs: property",
                "url": "https://docs.python.org/3/library/functions.html#property",
            }
        ],
    },
]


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
        ids = _ids(await call("get_goal_tree", {"goal_id": goal_id}))

        async def log(days_ago: int, hours: float, text: str, matches: list[tuple[str, int, str]]) -> None:
            await call(
                "submit_log",
                {
                    "goal_id": goal_id,
                    "raw_text": text,
                    "hours": hours,
                    "day": (today - timedelta(days=days_ago)).isoformat(),
                    "matches": [
                        {"topic_id": ids[t], "level": lv, "confidence": 0.85, "evidence": text, "evidence_kind": k}
                        for t, lv, k in matches
                    ],
                },
            )

        def focus(picks: list[tuple[str, str]], title: str, due: int, note: str = "", **more: Any) -> dict:
            return {
                "goal_id": goal_id,
                "picks": [{"kind": kind, "id": ids[t]} for kind, t in picks],
                "title": title,
                "note": note,
                "target_date": (today + timedelta(days=due)).isoformat(),
                **more,
            }

        # Focus 1: the core language, asked for by the learner, finished and closed.
        first = await call(
            "create_focus",
            focus([("section", "Core language")], "Core language", -12, learner_asked=True),
        )
        early = [entry for entry in LOGS if entry[0] > 12]
        for entry in early:
            await log(*entry)
        await call(
            "update_focus",
            {"focus_id": first["focus"]["id"], "changes": {"status": "closed"}, "learner_confirmed": True},
        )
        # Focus 2: the OOP section, with decorators again for a second round. Half done.
        second = await call(
            "create_focus",
            focus(
                [("section", "Learn OOP"), ("topic", "Decorators")],
                "Classes and the data model",
                3,
                "Finish OOP this week; decorators again until @retry works.",
                learner_asked=True,
            ),
        )
        for entry in LOGS[len(early) :]:
            await log(*entry)
        # Focus 3: suggested by the agent, waiting for the learner to start or dismiss it.
        third = await call(
            "create_focus",
            focus(
                [("section", "Generators and async")],
                "Generators and async",
                14,
                "Next after OOP: the LLM module streams tokens and calls APIs concurrently, so this comes first.",
            ),
        )

        plan = await call(
            "create_daily_plan",
            {
                "goal_id": goal_id,
                "hours": 1.75,
                "mode": "mixed",
                "window": "19:00-20:50",
                "summary": "Next in your OOP focus: inheritance, composition, then a read-only property.",
                "blocks": [
                    {k: v for k, v in b.items() if k != "topic"} | {"topic_id": ids[b["topic"]]} for b in TODAY_BLOCKS
                ],
            },
        )
        await call("update_plan_block", {"block_id": plan["blocks"][0]["id"], "status": "done"})
        await call("upsert_note_sheet", {"topic_id": ids["Dunder methods"], "markdown": NOTE})
        await call("create_quiz", {"topic_id": ids["Dunder methods"], "questions": QUIZ})
        tree = await call("get_goal_tree", {"goal_id": goal_id})
        module_a, module_b = tree["modules"][0]["id"], tree["modules"][1]["id"]
        await call(
            "set_target_dates",
            {
                "goal_id": goal_id,
                "learner_agreed": True,
                "modules": [
                    {"module_id": module_a, "date": (today + timedelta(days=4)).isoformat()},
                    {"module_id": module_b, "date": (today + timedelta(days=30)).isoformat()},
                ],
            },
        )

        await call(
            "propose_goal_change",
            {
                "goal_id": goal_id,
                "title": "Add profiling",
                "reason": "Your CSV parser is slow on big files (log on day 11). Profiling shows where the time goes.",
                "kind": "new",
                "source": "demo",
                "changes": [
                    {
                        "op": "add_topic",
                        "module_id": ids["Python for backend"],
                        "section_id": ids["Generators and async"],
                        "after_id": ids["Iterators and generators"],
                        "topic": _t(
                            (
                                "Profiling with cProfile",
                                1,
                                "Find where a program spends its time before changing anything.",
                                "cProfile; pstats; snakeviz; measure, change one thing, measure again",
                                "Halve the parser's run time and show the profile before and after",
                                "1. Python docs: The Python profilers.\n2. Profile the parser on a 100 MB file.",
                            )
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
                        "description": "The objects you use every day, on a local cluster.",
                        "sections": [
                            _section(
                                "Workloads",
                                "Run containers and keep them running.",
                                [
                                    (
                                        "Pods",
                                        1,
                                        "The smallest thing Kubernetes runs: one or more containers together.",
                                        "pod spec; containers; restart policy; kubectl get and describe",
                                        "Run a pod on kind and read its logs",
                                        "1. Kubernetes docs: Pods.\n2. kubectl run, logs, describe.",
                                    ),
                                    (
                                        "Deployments and rollouts",
                                        1.5,
                                        "Keep N copies running and change them safely.",
                                        "ReplicaSets; rolling updates; rollback; labels and selectors",
                                        "Roll out and roll back a Deployment",
                                        "1. Kubernetes docs: Deployments.\n2. Change the image, then undo it.",
                                    ),
                                ],
                            ),
                            _section(
                                "Networking",
                                "Reach your pods from inside and outside the cluster.",
                                [
                                    (
                                        "Services",
                                        1,
                                        "A stable address in front of changing pods.",
                                        "ClusterIP; NodePort; LoadBalancer; DNS inside the cluster",
                                        "Call one service from another by name",
                                        "1. Kubernetes docs: Service.\n2. Expose the app and curl it from a pod.",
                                    ),
                                    (
                                        "Ingress",
                                        1,
                                        "Route outside HTTP traffic to services.",
                                        "ingress controllers; host and path rules; TLS",
                                        "Expose the app through an Ingress",
                                        "1. Kubernetes docs: Ingress.\n2. Add ingress-nginx and a rule.",
                                    ),
                                ],
                            ),
                        ],
                    }
                ],
            },
        )

    with session_scope() as s:  # move dates back so Progress and Now have three weeks of history
        goal = s.get(Goal, goal_id)
        assert goal is not None
        start = goal.created_at - timedelta(days=START_DAYS_AGO)
        goal.created_at = start
        s.add(goal)
        for v in s.exec(select(GoalVersion).where(GoalVersion.goal_id == goal_id)).all():
            v.created_at = start
            s.add(v)

        def at(days_ago: int, hour: int) -> datetime:
            return datetime.combine(today - timedelta(days=days_ago), time(hour), tzinfo=UTC)

        dates = {first["focus"]["id"]: (21, 12), second["focus"]["id"]: (11, None), third["focus"]["id"]: (1, None)}
        for focus_id, (created, closed) in dates.items():
            row = s.get(Focus, focus_id)
            assert row is not None
            row.created_at = at(created, 9)
            row.closed_at = at(closed, 21) if closed is not None else None
            s.add(row)
        done = select(FocusItem).where(col(FocusItem.focus_id).in_(list(dates)), col(FocusItem.event_id).is_not(None))
        for item in s.exec(done).all():
            event = s.get(MasteryEvent, item.event_id)
            if event is not None:
                item.done_at = datetime.combine(event.day, time(20), tzinfo=UTC)
                s.add(item)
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
