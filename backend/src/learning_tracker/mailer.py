"""Sending email (password-reset codes) over SMTP, configured with LT_SMTP_* settings.

Gmail and most providers with two-step sign-in need an app password in LT_SMTP_PASSWORD, not the
account's own password. Without LT_SMTP_HOST, nothing is sent: the message goes to the server log,
so the person running the tracker can still pass a code on.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from .config import Settings, base_settings

log = logging.getLogger("learning_tracker.mail")


class MailError(Exception):
    """The mail server refused or could not be reached. The message is safe to show."""


def enabled(settings: Settings | None = None) -> bool:
    return bool((settings or base_settings()).smtp_host)


def send(to: str, subject: str, body: str, settings: Settings | None = None) -> bool:
    """Send a plain-text message. Returns False when email is not set up (the message is logged)."""
    settings = settings or base_settings()
    if not settings.smtp_host:
        log.warning("Email is not set up (LT_SMTP_HOST); message for %s: %s\n%s", to, subject, body)
        return False
    sender = settings.smtp_from or settings.smtp_user
    if not sender:
        raise MailError("Set LT_SMTP_FROM or LT_SMTP_USER to send email.")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg.set_content(body)
    try:
        if settings.smtp_security == "ssl":
            with smtplib.SMTP_SSL(
                settings.smtp_host, settings.smtp_port, context=ssl.create_default_context(), timeout=20
            ) as smtp:
                _login_and_send(smtp, settings, msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
                if settings.smtp_security == "starttls":
                    smtp.starttls(context=ssl.create_default_context())
                _login_and_send(smtp, settings, msg)
    except smtplib.SMTPAuthenticationError as exc:
        log.error("SMTP sign-in failed: %s", exc)
        raise MailError("The mail server refused the sign-in. Check LT_SMTP_USER and the app password.") from exc
    except (smtplib.SMTPException, OSError) as exc:
        log.error("Could not send email: %s", exc)
        raise MailError("Could not send the email right now. Try again later.") from exc
    return True


def _login_and_send(smtp: smtplib.SMTP, settings: Settings, msg: EmailMessage) -> None:
    if settings.smtp_user and settings.smtp_password:
        smtp.login(settings.smtp_user, settings.smtp_password)
    smtp.send_message(msg)


def reset_code_message(name: str, code: str, minutes: int) -> tuple[str, str]:
    subject = f"Your Learning Tracker code: {code}"
    body = (
        f"Hi{' ' + name if name else ''},\n\n"
        f"Your code to set a new password is:\n\n    {code}\n\n"
        f"It works for {minutes} minutes. If you didn't ask for it, ignore this email: your password stays as it is.\n"
    )
    return subject, body
