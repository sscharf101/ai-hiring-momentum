from __future__ import annotations
import os
import smtplib
from email.message import EmailMessage
from dotenv import load_dotenv
import config
from daily_report import generate_daily_report


def required(name):
    value = os.getenv(name)
    if not value:
        raise RuntimeError(f"Missing environment variable: {name}")
    return value


def send_daily_email():
    load_dotenv()
    host = required(config.SMTP_HOST_ENV)
    port = int(os.getenv(config.SMTP_PORT_ENV, "587"))
    user = required(config.SMTP_USER_ENV)
    password = required(config.SMTP_PASSWORD_ENV)
    sender = os.getenv(config.EMAIL_FROM_ENV, user)
    recipients = [
        address.strip()
        for address in required(config.EMAIL_TO_ENV).split(",")
        if address.strip()
    ]
    use_tls = os.getenv(config.EMAIL_USE_TLS_ENV, "true").lower() in {
        "1", "true", "yes", "y"
    }

    subject, body = generate_daily_report()
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = sender
    message["To"] = ", ".join(recipients)
    message.set_content(body)

    with smtplib.SMTP(host, port, timeout=60) as smtp:
        if use_tls:
            smtp.starttls()
        smtp.login(user, password)
        smtp.send_message(message)


if __name__ == "__main__":
    send_daily_email()
    print("Daily email sent.")
