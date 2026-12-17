from __future__ import annotations

from email.message import EmailMessage
import os
import smtplib
from dotenv import load_dotenv

import config


def smtp_settings() -> dict:
    load_dotenv()
    return {
        "host": os.getenv(config.SMTP_HOST_ENV),
        "port": int(os.getenv(config.SMTP_PORT_ENV, "587")),
        "user": os.getenv(config.SMTP_USER_ENV),
        "password": os.getenv(config.SMTP_PASSWORD_ENV),
        "sender": os.getenv(
            config.EMAIL_FROM_ENV,
            os.getenv(config.SMTP_USER_ENV, ""),
        ),
        "recipients": [
            value.strip()
            for value in os.getenv(config.EMAIL_TO_ENV, "").split(",")
            if value.strip()
        ],
        "use_tls": os.getenv(
            config.EMAIL_USE_TLS_ENV, "true"
        ).lower() in {"1", "true", "yes", "y"},
    }


def email_is_configured() -> bool:
    settings = smtp_settings()
    return all([
        settings["host"],
        settings["user"],
        settings["password"],
        settings["sender"],
        settings["recipients"],
    ])


def send_email(subject: str, body: str, html_body: str | None = None) -> None:
    settings = smtp_settings()
    if not email_is_configured():
        raise RuntimeError("SMTP email is not fully configured in .env.")

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings["sender"]
    message["To"] = ", ".join(settings["recipients"])
    message.set_content(body)
    if html_body:
        message.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(
        settings["host"],
        settings["port"],
        timeout=60,
    ) as smtp:
        if settings["use_tls"]:
            smtp.starttls()
        smtp.login(settings["user"], settings["password"])
        smtp.send_message(message)


def send_failure_alert(run_id: str, issues: list[str]) -> None:
    subject = f"[AI Infra ALERT] Pipeline issue {run_id}"
    body = (
        "The daily AI infrastructure collection pipeline needs attention.\n\n"
        + "\n".join(f"- {issue}" for issue in issues)
        + "\n\nThe database and prior snapshots were preserved."
    )
    send_email(subject, body)


def send_plain_email(subject: str, body: str) -> None:
    """Backward-compatible wrapper."""
    send_email(subject, body)
