"""Deliver the newsletter by email (SMTP) and optionally a phone push via ntfy.sh."""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

import requests

log = logging.getLogger(__name__)


def send_email(subject: str, html_body: str, text_body: str) -> bool:
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    user = os.environ.get("SMTP_USER", "")
    password = os.environ.get("SMTP_PASSWORD", "")
    to = [a.strip() for a in os.environ.get("NEWSLETTER_TO", "").split(",") if a.strip()]
    sender = os.environ.get("NEWSLETTER_FROM", user)
    if not (user and password and to):
        log.warning("Email not configured (SMTP_USER / SMTP_PASSWORD / NEWSLETTER_TO); skipping")
        return False
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = sender
    msg["To"] = ", ".join(to)
    msg.set_content(text_body)
    msg.add_alternative(html_body, subtype="html")
    ctx = ssl.create_default_context()
    if port == 465:
        with smtplib.SMTP_SSL(host, port, context=ctx, timeout=60) as s:
            s.login(user, password)
            s.send_message(msg)
    else:
        with smtplib.SMTP(host, port, timeout=60) as s:
            s.starttls(context=ctx)
            s.login(user, password)
            s.send_message(msg)
    log.info("Newsletter emailed to %s", ", ".join(to))
    return True


def send_push(title: str, body: str, url: str = "") -> bool:
    topic = os.environ.get("NTFY_TOPIC", "")
    if not topic:
        return False
    headers = {"Title": title.encode("utf-8")}
    if url:
        headers["Click"] = url
    try:
        requests.post(f"https://ntfy.sh/{topic}", data=body.encode("utf-8"), headers=headers, timeout=30)
        return True
    except requests.RequestException as e:
        log.warning("ntfy push failed: %s", e)
        return False
