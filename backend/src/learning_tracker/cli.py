"""Command line: ``learning-tracker serve | mcp-stdio | migrate``."""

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
