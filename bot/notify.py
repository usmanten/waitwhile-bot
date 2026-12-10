"""Sends alert emails through Gmail."""
from __future__ import annotations

import smtplib
import ssl
from email.message import EmailMessage
from pathlib import Path

from .config import Mail


def send(mail: Mail, subject: str, body: str, attachment: Path | None = None) -> bool:
    print(f"\n=== ALERT: {subject} ===\n{body}\n")
    if not mail.ready:
        print("(Email not set up, so the alert above was only printed.)")
        return False
    msg = EmailMessage()
    msg["Subject"] = f"[Booking bot] {subject}"
    msg["From"] = mail.gmail_address
    msg["To"] = ", ".join(mail.send_to)
    msg.set_content(body)
    if attachment and attachment.exists():
        msg.add_attachment(attachment.read_bytes(), maintype="image", subtype="png",
                           filename=attachment.name)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, context=ssl.create_default_context(),
                              timeout=30) as smtp:
            smtp.login(mail.gmail_address, mail.gmail_app_password)
            smtp.send_message(msg)
        return True
    except Exception as exc:  # never let a mail problem stop a booking
        print(f"Could not send email: {exc}")
        return False
