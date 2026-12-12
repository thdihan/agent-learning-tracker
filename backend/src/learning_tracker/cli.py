"""Command line: ``learning-tracker serve | mcp-stdio | migrate | demo | users | add-user | reset-password``."""

import argparse
import getpass
from contextlib import AbstractContextManager, nullcontext

from .config import get_settings


def _as_user(email: str | None) -> AbstractContextManager[None]:
    """Work in that account's data space; without --user, in the configured data folder (the owner's)."""
    if not email:
        return nullcontext()
    from . import auth

    user = auth.find_user(email)
    if user is None:
        raise SystemExit(f"No account with the email {email}. See `learning-tracker users`.")
    return auth.acting_as(user)


def _new_password(prompt: str = "New password: ") -> str:
    first = getpass.getpass(prompt)
    if getpass.getpass("Again: ") != first:
        raise SystemExit("The passwords don't match.")
    return first


def main() -> None:
    parser = argparse.ArgumentParser(prog="learning-tracker")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Run the dashboard, REST API and MCP server (HTTP).")
    serve.add_argument("--host")
    serve.add_argument("--port", type=int)
    serve.add_argument("--reload", action="store_true")
    stdio = sub.add_parser("mcp-stdio", help="Run only the MCP server over stdio (for clients that launch it).")
    stdio.add_argument("--user", metavar="EMAIL", help="Work in this account's data (default: the owner's).")
    sub.add_parser("migrate", help="Apply database migrations.")
    demo = sub.add_parser("demo", help="Add demo goals with three weeks of history, to explore the dashboard.")
    demo.add_argument("--reset", action="store_true", help="Replace the demo goals if they are already there.")
    demo.add_argument("--user", metavar="EMAIL", help="Add the demo to this account (default: the owner's).")
    sub.add_parser("users", help="List the accounts.")
    add = sub.add_parser("add-user", help="Create an account (works even when registration is closed).")
    add.add_argument("email")
    add.add_argument("--name", default="")
    reset = sub.add_parser("reset-password", help="Set a new password for an account.")
    reset.add_argument("email")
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

        with _as_user(args.user):
            upgrade_to_head()
            NotesRepo(get_settings().notes_dir).ensure()
            build_server().run("stdio")
    elif args.command == "migrate":
        from .migrate import upgrade_to_head

        upgrade_to_head()
        print(f"Database ready at {settings.db_path}")
    elif args.command == "demo":
        from .demo import DemoExists, seed_demo
        from .migrate import upgrade_to_head
        from .notes_repo import NotesRepo

        with _as_user(args.user):
            upgrade_to_head()
            NotesRepo(get_settings().notes_dir).ensure()
            try:
                result = seed_demo(reset=args.reset)
            except DemoExists as exc:
                raise SystemExit(str(exc)) from exc
        print(
            f"Added the demo: an active goal with {result['logs']} logs over three weeks, today's plan, notes and a "
            "waiting proposal, plus a draft goal. Open the dashboard to explore; delete them from the Roadmap "
            "screen when you are done."
        )
    elif args.command == "users":
        from . import auth

        with auth.auth_session() as s:
            from sqlmodel import select

            rows = s.exec(select(auth.User).order_by(auth.User.id)).all()  # type: ignore[arg-type]
        if not rows:
            print("No accounts yet. The first person to register on the dashboard becomes the owner.")
        for u in rows:
            print(f"{u.id:>3}  {u.email}  {u.name or '-'}{'  (owner)' if u.is_owner else ''}  {auth.space_dir(u)}")
    elif args.command == "add-user":
        from . import auth

        try:
            user = auth.register(args.email, _new_password("Password: "), args.name, by_admin=True)
        except auth.AuthError as exc:
            raise SystemExit(str(exc)) from exc
        print(f"Added {user.email}{' as the owner' if user.is_owner else ''}.")
    elif args.command == "reset-password":
        from . import auth

        user = auth.find_user(args.email)
        if user is None:
            raise SystemExit(f"No account with the email {args.email}.")
        try:
            auth.set_password(user.id or 0, _new_password())
        except auth.AuthError as exc:
            raise SystemExit(str(exc)) from exc
        print(f"New password set for {user.email}; every sign-in for it has ended.")
