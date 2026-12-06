"""Command line: ``learning-tracker serve | mcp-stdio | migrate | demo``."""

import argparse

from .config import get_settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="learning-tracker")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Run the dashboard, REST API and MCP server (HTTP).")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.add_argument("--reload", action="store_true")
    sub.add_parser("mcp-stdio", help="Run only the MCP server over stdio (for clients that launch it).")
    sub.add_parser("migrate", help="Apply database migrations.")
    demo = sub.add_parser("demo", help="Add demo goals with three weeks of history, to explore the dashboard.")
    demo.add_argument("--reset", action="store_true", help="Replace the demo goals if they are already there.")
    args = parser.parse_args()
    settings = get_settings()

    if args.command == "serve":
        import uvicorn

        uvicorn.run(
            "learning_tracker.app:create_app",
            factory=True,
            host=args.host or settings.host,
            port=args.port or settings.port,
            reload=args.reload,
        )
    elif args.command == "mcp-stdio":
        from .mcp_server import build_server
        from .migrate import upgrade_to_head
        from .notes_repo import NotesRepo

        upgrade_to_head()
        NotesRepo(settings.notes_dir).ensure()
        build_server().run("stdio")
    elif args.command == "migrate":
        from .migrate import upgrade_to_head

        upgrade_to_head()
        print(f"Database ready at {settings.db_path}")
    elif args.command == "demo":
        from .demo import DemoExists, seed_demo
        from .migrate import upgrade_to_head
        from .notes_repo import NotesRepo

        upgrade_to_head()
        NotesRepo(settings.notes_dir).ensure()
        try:
            result = seed_demo(reset=args.reset)
        except DemoExists as exc:
            raise SystemExit(str(exc)) from exc
        print(
            f"Added the demo: an active goal with {result['logs']} logs over three weeks, today's plan, notes and a "
            "waiting proposal, plus a draft goal. Open the dashboard to explore; delete them from the Roadmap "
            "screen when you are done."
        )
