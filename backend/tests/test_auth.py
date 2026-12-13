"""Accounts: registration, sign-in, separate data per account, agent tokens and password reset."""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from learning_tracker import auth, config, db, mailer
from learning_tracker.app import create_app

PASSWORD = "correct horse"
REAL_SEND = mailer.send  # the fixture captures email; the mailer test calls the real one


@pytest.fixture(autouse=True)
def accounts(monkeypatch: pytest.MonkeyPatch, isolated_data_dir: Path) -> Iterator[list[tuple[str, str, str]]]:
    """Accounts on, and every email captured instead of sent."""
    monkeypatch.setenv("LT_AUTH", "accounts")
    config.get_settings.cache_clear()
    db.get_engine.cache_clear()
    auth.reset_engines()
    sent: list[tuple[str, str, str]] = []

    def capture(to: str, subject: str, body: str, settings: Any = None) -> bool:
        sent.append((to, subject, body))
        return True

    monkeypatch.setattr(mailer, "send", capture)
    yield sent


def client() -> TestClient:
    return TestClient(create_app(), base_url="http://localhost:8765")


def register(c: TestClient, email: str, name: str = "") -> dict[str, Any]:
    r = c.post("/api/auth/register", json={"email": email, "password": PASSWORD, "name": name})
    assert r.status_code == 200, r.text
    return r.json()


def new_goal(c: TestClient, title: str, **headers: str) -> int:
    r = c.post("/api/goals", json={"title": title, "hours_per_week": 3}, headers=headers)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def goal_titles(c: TestClient, **headers: str) -> list[str]:
    r = c.get("/api/goals", headers=headers)
    assert r.status_code == 200, r.text
    return [g["title"] for g in r.json()]


def mcp_call(c: TestClient, token: str, tool: str, args: dict[str, Any] | None = None) -> Any:
    r = c.post(
        "/mcp",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
        },
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": args or {}}},
    )
    assert r.status_code == 200, r.text
    text = r.text
    payload = json.loads(text.split("data: ", 1)[1].splitlines()[0]) if text.startswith("event:") else r.json()
    content = payload["result"]["structuredContent"]
    return content.get("result", content)


def test_signed_out_requests_are_refused_and_the_first_account_is_the_owner(isolated_data_dir: Path) -> None:
    with client() as c:
        assert c.get("/api/health").status_code == 200
        refused = c.get("/api/goals")
        assert refused.status_code == 401 and refused.json()["code"] == "auth_required"
        assert c.post("/mcp", json={}).status_code == 401
        session = c.get("/api/auth/session").json()
        assert session["mode"] == "accounts" and session["user"] is None and session["registration_open"]
        assert session["has_accounts"] is False

        me = register(c, "Owner@Example.com", "Ada")
        assert me["user"]["email"] == "owner@example.com" and me["user"]["is_owner"]
        assert c.get("/api/auth/session").json()["user"]["name"] == "Ada"
        new_goal(c, "Owner's goal")
        assert goal_titles(c) == ["Owner's goal"]
    # The owner keeps the configured data folder: a tracker from before accounts becomes theirs.
    assert (isolated_data_dir / "app.db").exists() and (isolated_data_dir / "auth.db").exists()


def test_each_account_sees_only_its_own_data(isolated_data_dir: Path) -> None:
    with client() as owner, client() as other:
        register(owner, "owner@example.com")
        register(other, "other@example.com")
        owner_goal = new_goal(owner, "Owner's goal")
        other_goal = new_goal(other, "Other's goal")
        assert goal_titles(owner) == ["Owner's goal"]
        assert goal_titles(other) == ["Other's goal"]
        # Ids repeat across accounts, and one account's id never reaches the other's data.
        assert owner_goal == other_goal
        assert owner.get(f"/api/goals/{owner_goal}/tree").json()["title"] == "Owner's goal"
        assert other.get(f"/api/goals/{other_goal}/tree").json()["title"] == "Other's goal"
        assert other.get(f"/api/goals/{other_goal + 1}/tree").status_code == 404
    assert (isolated_data_dir / "users" / "2" / "app.db").exists()
    assert (isolated_data_dir / "users" / "2" / "notes" / ".git").exists()


def test_each_account_has_its_own_calendar_feed() -> None:
    with client() as owner, client() as other:
        register(owner, "owner@example.com")
        register(other, "other@example.com")
        for c, title in ((owner, "Owner's goal"), (other, "Other's goal")):
            r = c.post("/api/goals", json={"title": title, "target_date": "2030-01-31"})
            assert r.status_code == 200, r.text
        owner_link = owner.post("/api/calendar/key").json()["path"]
        other_link = other.post("/api/calendar/key").json()["path"]
        assert other.get("/api/calendar").json()["exists"]
    with client() as nobody:  # calendar apps send no sign-in: the key alone picks the account
        assert "SUMMARY:Target: Owner's goal" in nobody.get(owner_link).text
        feed = nobody.get(other_link).text
        assert "Other's goal" in feed and "Owner's goal" not in feed
        assert nobody.get("/api/calendar").status_code == 401


def test_sign_in_sign_out_and_lockout() -> None:
    with client() as c:
        register(c, "ada@example.com")
        c.post("/api/auth/logout")
        assert c.get("/api/goals").status_code == 401
        assert c.post("/api/auth/login", json={"email": "ada@example.com", "password": "nope-nope"}).status_code == 401
        ok = c.post("/api/auth/login", json={"email": " ADA@example.com ", "password": PASSWORD})
        assert ok.status_code == 200 and c.get("/api/goals").status_code == 200
        c.post("/api/auth/logout")
        for _ in range(auth.LOGIN_FAILURES):
            c.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong-one"})
        locked = c.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
        assert locked.status_code == 429


def test_registration_rules(monkeypatch: pytest.MonkeyPatch) -> None:
    with client() as c:
        assert c.post("/api/auth/register", json={"email": "x", "password": PASSWORD}).status_code == 400
        short = c.post("/api/auth/register", json={"email": "a@example.com", "password": "short"})
        assert short.status_code == 400 and "8 characters" in short.json()["detail"]
        register(c, "a@example.com")
    with client() as c:
        again = c.post("/api/auth/register", json={"email": "A@example.com", "password": PASSWORD})
        assert again.status_code == 409
    monkeypatch.setenv("LT_REGISTRATION", "closed")
    config.get_settings.cache_clear()
    with client() as c:
        assert c.get("/api/auth/session").json()["registration_open"] is False
        closed = c.post("/api/auth/register", json={"email": "b@example.com", "password": PASSWORD})
        assert closed.status_code == 403
    auth.register("b@example.com", PASSWORD, by_admin=True)  # the CLI can still add people


def test_agent_tokens_act_for_their_account_only(monkeypatch: pytest.MonkeyPatch) -> None:
    with client() as owner, client() as other:
        register(owner, "owner@example.com")
        register(other, "other@example.com")
        new_goal(owner, "Owner's goal")
        new_goal(other, "Other's goal")
        made = other.post("/api/auth/tokens", json={"name": "Claude Code"}).json()
        token = made["token"]
        assert token.startswith("lt_") and made["hint"] == token[:9]
        listed = other.get("/api/auth/tokens").json()
        assert [t["name"] for t in listed] == ["Claude Code"] and "token" not in listed[0]

    with client() as agent:  # no cookie: the token alone picks the account
        bearer = {"Authorization": f"Bearer {token}"}
        assert goal_titles(agent, **bearer) == ["Other's goal"]
        overview = mcp_call(agent, token, "get_overview")
        assert [g["title"] for g in overview["goals"]] == ["Other's goal"]
        assert agent.get("/api/goals", headers={"Authorization": "Bearer lt_not-a-token"}).status_code == 401

    with client() as other:
        other.post("/api/auth/login", json={"email": "other@example.com", "password": PASSWORD})
        assert other.get("/api/auth/tokens").json()[0]["last_used_at"] is not None
        other.delete(f"/api/auth/tokens/{made['id']}")
        assert other.get("/api/goals", headers={"Authorization": f"Bearer {token}"}).status_code == 200  # cookie
    with client() as agent:
        assert agent.get("/api/goals", headers={"Authorization": f"Bearer {token}"}).status_code == 401

    # A tracker that used LT_API_TOKEN keeps working: the shared token acts as the owner.
    monkeypatch.setenv("LT_API_TOKEN", "s3cret-legacy")
    config.get_settings.cache_clear()
    with client() as agent:
        assert goal_titles(agent, Authorization="Bearer s3cret-legacy") == ["Owner's goal"]


def test_cross_site_writes_with_a_cookie_are_refused() -> None:
    with client() as c:
        register(c, "ada@example.com")
        evil = c.post("/api/goals", json={"title": "x"}, headers={"Origin": "https://evil.example"})
        assert evil.status_code == 403
        same = c.post("/api/goals", json={"title": "Mine"}, headers={"Origin": "http://localhost:8765"})
        assert same.status_code == 200


def test_password_reset_by_emailed_code(accounts: list[tuple[str, str, str]]) -> None:
    with client() as old_browser:
        register(old_browser, "ada@example.com", "Ada")
    with client() as c:
        unknown = c.post("/api/auth/forgot", json={"email": "nobody@example.com"})
        assert unknown.status_code == 200 and unknown.json()["sent"] and accounts == []
        assert c.post("/api/auth/forgot", json={"email": "ada@example.com"}).json()["sent"]
        assert len(accounts) == 1
        to, subject, body = accounts[0]
        code = subject.rsplit(" ", 1)[1]
        assert to == "ada@example.com" and code.isdigit() and len(code) == 6 and f"    {code}" in body
        c.post("/api/auth/forgot", json={"email": "ada@example.com"})
        assert len(accounts) == 1  # one code a minute

        wrong = "000000" if code != "000000" else "111111"
        bad = c.post("/api/auth/reset", json={"email": "ada@example.com", "code": wrong, "password": "a new password"})
        assert bad.status_code == 400
        weak = c.post("/api/auth/reset", json={"email": "ada@example.com", "code": code, "password": "short"})
        assert weak.status_code == 400
        done = c.post("/api/auth/reset", json={"email": "ada@example.com", "code": code, "password": "a new password"})
        assert done.status_code == 200 and done.json()["user"]["email"] == "ada@example.com"
        assert c.get("/api/goals").status_code == 200  # signed in by the reset
        again = c.post("/api/auth/reset", json={"email": "ada@example.com", "code": code, "password": "another one!"})
        assert again.status_code == 400  # a code works once

    with client() as c:
        assert c.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD}).status_code == 401
        assert (
            c.post("/api/auth/login", json={"email": "ada@example.com", "password": "a new password"}).status_code
            == 200
        )


def test_wrong_codes_use_up_the_code(accounts: list[tuple[str, str, str]]) -> None:
    auth.register("ada@example.com", PASSWORD)
    with client() as c:
        c.post("/api/auth/forgot", json={"email": "ada@example.com"})
        code = accounts[0][1].rsplit(" ", 1)[1]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(auth.RESET_ATTEMPTS):
            c.post("/api/auth/reset", json={"email": "ada@example.com", "code": wrong, "password": "a new password"})
        late = c.post("/api/auth/reset", json={"email": "ada@example.com", "code": code, "password": "a new password"})
        assert late.status_code == 400


def test_change_password_and_name() -> None:
    with client() as c, client() as elsewhere:
        register(c, "ada@example.com")
        elsewhere.post("/api/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
        wrong = c.post("/api/auth/password", json={"current_password": "nope-nope", "new_password": "a new password"})
        assert wrong.status_code == 403
        ok = c.post("/api/auth/password", json={"current_password": PASSWORD, "new_password": "a new password"})
        assert ok.status_code == 200
        assert c.get("/api/goals").status_code == 200  # this browser stays signed in
        assert elsewhere.get("/api/goals").status_code == 401  # every other sign-in ends
        assert c.patch("/api/auth/me", json={"name": "Ada L."}).json()["user"]["name"] == "Ada L."


def test_mailer_uses_starttls_and_the_app_password(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            calls.append(("connect", host, port))

        def __enter__(self) -> "FakeSMTP":
            return self

        def __exit__(self, *_: Any) -> None:
            calls.append(("quit",))

        def starttls(self, context: Any) -> None:
            calls.append(("starttls",))

        def login(self, user: str, password: str) -> None:
            calls.append(("login", user, password))

        def send_message(self, msg: Any) -> None:
            calls.append(("send", msg["To"], msg["From"], msg["Subject"]))

    import smtplib

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    settings = config.Settings(
        smtp_host="smtp.gmail.com", smtp_user="me@gmail.com", smtp_password="abcd efgh ijkl mnop", auth="accounts"
    )
    assert REAL_SEND("ada@example.com", "Hi", "Body", settings) is True
    assert calls == [
        ("connect", "smtp.gmail.com", 587),
        ("starttls",),
        ("login", "me@gmail.com", "abcd efgh ijkl mnop"),
        ("send", "ada@example.com", "me@gmail.com", "Hi"),
        ("quit",),
    ]
    assert REAL_SEND("ada@example.com", "Hi", "Body", config.Settings(auth="accounts")) is False  # not set up


def test_an_agent_without_a_valid_token_is_told_how_to_get_one(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<!doctype html><title>dashboard</title>")
    monkeypatch.setenv("LT_STATIC_DIR", str(static))
    config.get_settings.cache_clear()
    with client() as c:
        missing = c.post("/mcp", json={})
        assert missing.status_code == 401 and missing.json()["code"] == "token_required"
        assert missing.headers["www-authenticate"].startswith("Bearer ")
        assert "Agent tokens" in missing.json()["detail"]
        wrong = c.post("/mcp", json={}, headers={"Authorization": "Bearer lt_not-a-token"})
        assert wrong.status_code == 401 and wrong.json()["code"] == "invalid_token"
        assert 'error="invalid_token"' in wrong.headers["www-authenticate"]
        # OAuth discovery probes get a plain 404, never the dashboard page.
        for probe in (
            "/.well-known/oauth-protected-resource/mcp",
            "/.well-known/oauth-authorization-server",
            "/register",
        ):
            r = c.get(probe)
            assert r.status_code == 404 and "dashboard" not in r.text, probe
        assert "dashboard" in c.get("/roadmap").text
