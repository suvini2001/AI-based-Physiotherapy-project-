"""
backend/mailer.py — sends the password-reset email.

Configure in backend/.env:
    SMTP_HOST=smtp.gmail.com          (or your provider)
    SMTP_PORT=587
    SMTP_USERNAME=you@example.com
    SMTP_PASSWORD=<app password>      (for Gmail: an App Password, not your normal password)
    SMTP_FROM=PhysioAI <you@example.com>
    SMTP_STARTTLS=1                   (0 for port 465 / SSL, see SMTP_SSL)
    SMTP_SSL=0
    APP_URL=http://localhost:8080     (the address patients open; used in the link)

Without SMTP_HOST (local development) nothing is sent: the message, including
the link, is printed in the backend window and appended to backend/dev_mail.log
so you can test the flow. Never leave it like that on a real server.
"""
import os
import smtplib
import ssl
from datetime import datetime, timezone
from email.message import EmailMessage
from pathlib import Path

DEV_LOG = Path(__file__).resolve().parent / "dev_mail.log"


def app_url() -> str:
    return os.getenv("APP_URL", "http://localhost:8080").rstrip("/")


def email_configured() -> bool:
    return bool(os.getenv("SMTP_HOST"))


def send_email(to: str, subject: str, body: str) -> None:
    host = os.getenv("SMTP_HOST")
    if not host:
        note = (f"[mail:dev] {datetime.now(timezone.utc).isoformat()} to={to}\n"
                f"Subject: {subject}\n{body}\n{'-' * 60}\n")
        print(note, flush=True)
        with DEV_LOG.open("a", encoding="utf-8") as fh:
            fh.write(note)
        return
    msg = EmailMessage()
    msg["From"] = os.getenv("SMTP_FROM") or os.getenv("SMTP_USERNAME", "")
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    port = int(os.getenv("SMTP_PORT", "587"))
    user, password = os.getenv("SMTP_USERNAME"), os.getenv("SMTP_PASSWORD")
    context = ssl.create_default_context()
    if os.getenv("SMTP_SSL", "0") == "1":
        with smtplib.SMTP_SSL(host, port, context=context, timeout=20) as smtp:
            if user:
                smtp.login(user, password or "")
            smtp.send_message(msg)
        return
    with smtplib.SMTP(host, port, timeout=20) as smtp:
        if os.getenv("SMTP_STARTTLS", "1") == "1":
            smtp.starttls(context=context)
        if user:
            smtp.login(user, password or "")
        smtp.send_message(msg)
