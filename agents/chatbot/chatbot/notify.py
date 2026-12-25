"""Tells the team about booked calls: a webhook (Slack, Zapier, a
WhatsApp provider, n8n...) and/or email. Both are optional and configured by
the operator, never by chat content. Sending runs in a background thread so
the visitor isn't kept waiting."""

import logging
import smtplib
import threading
from email.message import EmailMessage
from typing import Callable

import httpx

from chatbot.config import Settings

logger = logging.getLogger(__name__)


class Notifier:
    def __init__(self, settings: Settings, http_client: httpx.Client | None = None,
                 background: bool = True) -> None:
        self.settings = settings
        self._client = http_client
        self.background = background

    @property
    def configured(self) -> bool:
        s = self.settings
        return bool(s.webhook_url or (s.smtp_host and s.notify_email))

    def send(self, kind: str, subject: str, body: str, payload: dict,
             on_sent: Callable[[], None] | None = None) -> None:
        def run():
            sent = False
            if self.settings.webhook_url:
                sent |= self._webhook(kind, subject, body, payload)
            if self.settings.smtp_host and self.settings.notify_email:
                sent |= self._email(subject, body)
            if sent and on_sent:
                on_sent()

        if self.background:
            threading.Thread(target=run, daemon=True).start()
        else:
            run()

    def _webhook(self, kind: str, subject: str, body: str, payload: dict) -> bool:
        data = {"type": kind, "site": self.settings.site_name, "text": f"*{subject}*\n{body}", **payload}
        try:
            client = self._client or httpx.Client(timeout=10)
            try:
                resp = client.post(self.settings.webhook_url, json=data)
                resp.raise_for_status()
            finally:
                if self._client is None:
                    client.close()
            return True
        except httpx.HTTPError:
            logger.exception("Booking webhook failed")
            return False

    def _email(self, subject: str, body: str) -> bool:
        s = self.settings
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, s.smtp_user or s.notify_email, s.notify_email
        msg.set_content(body)
        try:
            with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=15) as smtp:
                smtp.starttls()
                if s.smtp_user and s.smtp_password:
                    smtp.login(s.smtp_user, s.smtp_password)
                smtp.send_message(msg)
            return True
        except (OSError, smtplib.SMTPException):
            logger.exception("Booking email failed")
            return False
