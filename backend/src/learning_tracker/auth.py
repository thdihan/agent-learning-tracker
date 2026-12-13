"""Accounts: registration, sign-in sessions, per-account agent tokens and password reset by email code.

Each account has its own data space: its own database, notes repo and inbox. The first account (the
owner) keeps the configured data folder, so a tracker that ran before accounts existed becomes
theirs; every other account lives in ``<data>/users/<id>``. Everything that touches data goes
through ``config.get_settings()`` and ``db.get_engine()``, which follow the space set here, so one
account can never read another's goals, notes or files.

Account records live in their own database, ``<data>/auth.db``, outside every space.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import Engine
from sqlalchemy.orm import registry
from sqlmodel import Field, Session, SQLModel, col, select

from .config import base_settings, data_space
from .db import make_engine


class AuthError(Exception):
    """A refused account action. The message is shown to the person."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


def utcnow() -> datetime:
    return datetime.now(UTC)


def _aware(dt: datetime) -> datetime:
    """SQLite drops the time zone; every time here is UTC."""
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


# --- tables (auth.db) -------------------------------------------------------------------------


class AuthModel(SQLModel, registry=registry()):
    """Tables of auth.db, kept apart from the tracker's own tables (and their migrations)."""


class User(AuthModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    email: str = Field(index=True, unique=True)  # stored lower-case
    name: str = ""
    password_hash: str
    is_owner: bool = False  # the first account: it keeps the configured data folder
    created_at: datetime = Field(default_factory=utcnow)


class AuthSession(AuthModel, table=True):
    """A signed-in browser. Only a hash of the cookie's value is stored."""

    token_hash: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime


class AgentToken(AuthModel, table=True):
    """A token an agent sends as ``Authorization: Bearer <token>``; it acts for this account only."""

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    name: str = ""
    token_hash: str = Field(index=True, unique=True)
    hint: str = ""  # the first characters, to tell tokens apart
    created_at: datetime = Field(default_factory=utcnow)
    last_used_at: datetime | None = None


class CalendarKey(AuthModel, table=True):
    """The private key of an account's calendar feed (``/calendar/<key>.ics``). One per account;
    user_id 0 is the shared tracker when accounts are off. Only a hash is stored."""

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(index=True, unique=True)
    key_hash: str = Field(index=True, unique=True)
    hint: str = ""
    created_at: datetime = Field(default_factory=utcnow)


class ResetCode(AuthModel, table=True):
    """A six-digit code sent by email to set a new password."""

    id: int | None = Field(default=None, primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    code_hash: str
    created_at: datetime = Field(default_factory=utcnow)
    expires_at: datetime
    attempts: int = 0
    used_at: datetime | None = None


RESET_MINUTES = 15
RESET_ATTEMPTS = 5
RESET_RESEND_SECONDS = 60
LOGIN_FAILURES = 5
LOGIN_LOCK_SECONDS = 60
MIN_PASSWORD = 8
TOKEN_PREFIX = "lt_"

_engines: dict[str, Engine] = {}
_engines_lock = threading.Lock()


def auth_engine() -> Engine:
    """The engine of auth.db in the configured data folder (created on first use)."""
    data_dir = base_settings().data_dir
    key = str(data_dir.resolve())
    with _engines_lock:
        engine = _engines.get(key)
        if engine is None:
            data_dir.mkdir(parents=True, exist_ok=True)
            engine = make_engine(f"sqlite:///{data_dir / 'auth.db'}")
            AuthModel.metadata.create_all(engine)
            _engines[key] = engine
        return engine


def reset_engines() -> None:
    """Close and forget every auth.db engine and prepared space (tests switch data folders)."""
    with _engines_lock:
        for engine in _engines.values():
            engine.dispose()
        _engines.clear()
    with _spaces_lock:
        _ready.clear()
    _failures.clear()


@contextmanager
def auth_session() -> Iterator[Session]:
    with Session(auth_engine(), expire_on_commit=False) as s:
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise


# --- secrets ----------------------------------------------------------------------------------

_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), dklen=32, n=int(n), r=int(r), p=int(p))
    except ValueError:
        return False
    return hmac.compare_digest(got.hex(), digest)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _clean_email(email: str) -> str:
    email = email.strip().lower()
    local, _, domain = email.partition("@")
    if not local or "." not in domain or " " in email or len(email) > 254:
        raise AuthError("Enter a valid email address.")
    return email


def _check_new_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise AuthError(f"Use at least {MIN_PASSWORD} characters for the password.")
    if len(password) > 1024:
        raise AuthError("That password is too long.")


# --- spaces -----------------------------------------------------------------------------------

_current: ContextVar[User | None] = ContextVar("lt_user", default=None)
_ready: set[str] = set()
_spaces_lock = threading.Lock()


def space_dir(user: User) -> Path:
    base = base_settings().data_dir
    return base if user.is_owner else base / "users" / str(user.id)


def prepare_space(data_dir: Path) -> None:
    """Create and migrate an account's database and notes repo, once per process."""
    key = str(data_dir.resolve())
    if key in _ready:
        return
    with _spaces_lock:
        if key in _ready:
            return
        from .migrate import upgrade_to_head
        from .notes_repo import NotesRepo

        with data_space(data_dir):
            data_dir.mkdir(parents=True, exist_ok=True)
            upgrade_to_head()
            NotesRepo(data_dir / "notes").ensure()
        _ready.add(key)


@contextmanager
def acting_as(user: User | None) -> Iterator[None]:
    """Run the block as this account: its data space and ``current_user()``."""
    if user is None:
        yield
        return
    path = space_dir(user)
    prepare_space(path)
    token = _current.set(user)
    try:
        with data_space(path):
            yield
    finally:
        _current.reset(token)


def current_user() -> User | None:
    return _current.get()


def user_dict(user: User) -> dict[str, object]:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "is_owner": user.is_owner,
        "created_at": _aware(user.created_at).isoformat(),
    }


# --- accounts ---------------------------------------------------------------------------------


def count_users() -> int:
    with auth_session() as s:
        return len(s.exec(select(User.id)).all())


def registration_open() -> bool:
    return base_settings().registration == "open" or count_users() == 0


def find_user(email: str) -> User | None:
    with auth_session() as s:
        return s.exec(select(User).where(User.email == email.strip().lower())).first()


def owner() -> User | None:
    with auth_session() as s:
        return s.exec(select(User).where(col(User.is_owner).is_(True))).first()


def register(email: str, password: str, name: str = "", *, by_admin: bool = False) -> User:
    """Create an account. The first one becomes the owner and keeps the existing data."""
    email = _clean_email(email)
    _check_new_password(password)
    with auth_session() as s:
        first = s.exec(select(User.id)).first() is None
        if not first and not by_admin and base_settings().registration != "open":
            raise AuthError("Registration is closed on this tracker. Ask its owner for an account.", 403)
        if s.exec(select(User).where(User.email == email)).first() is not None:
            raise AuthError("An account with this email already exists. Sign in, or reset the password.", 409)
        user = User(email=email, name=name.strip()[:120], password_hash=hash_password(password), is_owner=first)
        s.add(user)
        s.flush()
        s.refresh(user)
    return user


def _locked_out(email: str) -> bool:
    fails, until = _failures.get(email, (0, 0.0))
    return fails >= LOGIN_FAILURES and time.monotonic() < until


_failures: dict[str, tuple[int, float]] = {}


def authenticate(email: str, password: str) -> User:
    email = email.strip().lower()
    if _locked_out(email):
        raise AuthError("Too many tries. Wait a minute, then try again.", 429)
    user = find_user(email)
    if user is None or not check_password(password, user.password_hash):
        fails, until = _failures.get(email, (0, 0.0))
        fails = fails if time.monotonic() < until else 0  # an old lock has run out: count afresh
        _failures[email] = (fails + 1, time.monotonic() + LOGIN_LOCK_SECONDS)
        raise AuthError("That email and password don't match an account.", 401)
    _failures.pop(email, None)
    return user


def set_password(user_id: int, password: str) -> None:
    """Set a new password and sign the account out everywhere."""
    _check_new_password(password)
    with auth_session() as s:
        user = s.get(User, user_id)
        if user is None:
            raise AuthError("No such account.", 404)
        user.password_hash = hash_password(password)
        s.add(user)
        for row in s.exec(select(AuthSession).where(AuthSession.user_id == user_id)).all():
            s.delete(row)


def change_password(user: User, current: str, new: str) -> None:
    if not check_password(current, user.password_hash):
        raise AuthError("Your current password isn't right.", 403)
    set_password(user.id or 0, new)


def rename(user: User, name: str) -> User:
    with auth_session() as s:
        row = s.get(User, user.id)
        if row is None:
            raise AuthError("No such account.", 404)
        row.name = name.strip()[:120]
        s.add(row)
        s.flush()
        s.refresh(row)
        return row


# --- sessions ---------------------------------------------------------------------------------


def start_session(user: User) -> str:
    """A new sign-in; returns the cookie value."""
    token = secrets.token_urlsafe(32)
    days = base_settings().session_days
    with auth_session() as s:
        s.add(
            AuthSession(token_hash=_hash_token(token), user_id=user.id or 0, expires_at=utcnow() + timedelta(days=days))
        )
        for old in s.exec(select(AuthSession).where(col(AuthSession.expires_at) < utcnow())).all():
            s.delete(old)
    return token


def end_session(token: str) -> None:
    with auth_session() as s:
        row = s.get(AuthSession, _hash_token(token))
        if row is not None:
            s.delete(row)


def user_for_session(token: str) -> User | None:
    with auth_session() as s:
        row = s.get(AuthSession, _hash_token(token))
        if row is None:
            return None
        if _aware(row.expires_at) < utcnow():
            s.delete(row)
            return None
        return s.get(User, row.user_id)


# --- agent tokens -----------------------------------------------------------------------------


def create_token(user: User, name: str) -> tuple[AgentToken, str]:
    """A new agent token; the plain value is returned once and never stored."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    row = AgentToken(
        user_id=user.id or 0, name=name.strip()[:80] or "Agent", token_hash=_hash_token(token), hint=token[:9]
    )
    with auth_session() as s:
        s.add(row)
        s.flush()
        s.refresh(row)
    return row, token


def list_tokens(user: User) -> list[AgentToken]:
    with auth_session() as s:
        return list(s.exec(select(AgentToken).where(AgentToken.user_id == user.id).order_by(col(AgentToken.id))).all())


def revoke_token(user: User, token_id: int) -> None:
    with auth_session() as s:
        row = s.get(AgentToken, token_id)
        if row is None or row.user_id != user.id:
            raise AuthError("No such token.", 404)
        s.delete(row)


def token_dict(row: AgentToken) -> dict[str, object]:
    return {
        "id": row.id,
        "name": row.name,
        "hint": row.hint,
        "created_at": _aware(row.created_at).isoformat(),
        "last_used_at": _aware(row.last_used_at).isoformat() if row.last_used_at else None,
    }


def user_for_token(token: str) -> User | None:
    """The account an agent token belongs to. LT_API_TOKEN acts as the owner."""
    legacy = base_settings().api_token
    if legacy and hmac.compare_digest(token, legacy):
        return owner()
    if not token.startswith(TOKEN_PREFIX):
        return None
    with auth_session() as s:
        row = s.exec(select(AgentToken).where(AgentToken.token_hash == _hash_token(token))).first()
        if row is None:
            return None
        now = utcnow()
        if row.last_used_at is None or now - _aware(row.last_used_at) > timedelta(minutes=1):
            row.last_used_at = now
            s.add(row)
        return s.get(User, row.user_id)


# --- calendar feed keys -------------------------------------------------------------------------

CALENDAR_PREFIX = "cal_"


def calendar_key_info(user_id: int) -> dict[str, object]:
    with auth_session() as s:
        row = s.exec(select(CalendarKey).where(CalendarKey.user_id == user_id)).first()
        if row is None:
            return {"exists": False, "hint": None, "created_at": None}
        return {"exists": True, "hint": row.hint, "created_at": _aware(row.created_at).isoformat()}


def new_calendar_key(user_id: int) -> str:
    """A new feed key for the account, replacing its old one (whose link stops working)."""
    key = CALENDAR_PREFIX + secrets.token_urlsafe(24)
    with auth_session() as s:
        for row in s.exec(select(CalendarKey).where(CalendarKey.user_id == user_id)).all():
            s.delete(row)
        s.flush()
        s.add(CalendarKey(user_id=user_id, key_hash=_hash_token(key), hint=key[:8]))
    return key


def revoke_calendar_key(user_id: int) -> bool:
    with auth_session() as s:
        rows = s.exec(select(CalendarKey).where(CalendarKey.user_id == user_id)).all()
        for row in rows:
            s.delete(row)
        return bool(rows)


def calendar_key_owner(key: str) -> int | None:
    """The user id a feed key belongs to (0: the shared tracker), or None."""
    if not key.startswith(CALENDAR_PREFIX):
        return None
    with auth_session() as s:
        row = s.exec(select(CalendarKey).where(CalendarKey.key_hash == _hash_token(key))).first()
        return row.user_id if row else None


def get_user(user_id: int) -> User | None:
    with auth_session() as s:
        return s.get(User, user_id)


# --- password reset ---------------------------------------------------------------------------


def request_reset(email: str) -> tuple[User, str] | None:
    """A new reset code for this email's account, or None when there is no account or a code was
    sent less than a minute ago. The caller sends the code; it never says whether the account exists."""
    try:
        email = _clean_email(email)
    except AuthError:
        return None
    with auth_session() as s:
        user = s.exec(select(User).where(User.email == email)).first()
        if user is None:
            return None
        latest = s.exec(
            select(ResetCode).where(ResetCode.user_id == user.id).order_by(col(ResetCode.id).desc())
        ).first()
        if latest and utcnow() - _aware(latest.created_at) < timedelta(seconds=RESET_RESEND_SECONDS):
            return None
        for old in s.exec(select(ResetCode).where(ResetCode.user_id == user.id)).all():
            s.delete(old)
        code = f"{secrets.randbelow(1_000_000):06d}"
        s.add(
            ResetCode(
                user_id=user.id or 0,
                code_hash=_hash_token(code),
                expires_at=utcnow() + timedelta(minutes=RESET_MINUTES),
            )
        )
        return user, code


def reset_password(email: str, code: str, password: str) -> User:
    """Check the emailed code and set the new password. Wrong codes count against a limit."""
    _check_new_password(password)
    bad = AuthError("That code isn't right or has expired. Ask for a new one.", 400)
    with auth_session() as s:
        user = s.exec(select(User).where(User.email == email.strip().lower())).first()
        if user is None:
            raise bad
        row = s.exec(select(ResetCode).where(ResetCode.user_id == user.id, col(ResetCode.used_at).is_(None))).first()
        if row is None or _aware(row.expires_at) < utcnow() or row.attempts >= RESET_ATTEMPTS:
            raise bad
        if not hmac.compare_digest(_hash_token(code.strip()), row.code_hash):
            row.attempts += 1
            s.add(row)
            s.commit()
            raise bad
        row.used_at = utcnow()
        s.add(row)
        user_id = user.id or 0
    set_password(user_id, password)
    _failures.pop(user.email, None)
    return user
