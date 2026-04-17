"""Basit Gmail SMTP bildirim katmanı.

Env vars (.env):
    GMAIL_USER=kaan.ustundag93@gmail.com
    GMAIL_APP_PASSWORD=xxxx xxxx xxxx xxxx   (Google app password, 16 char)
    NOTIFY_EMAIL=kaan.ustundag93@gmail.com   (alıcı; user ile aynı olabilir)

Kurulum:
    1. Google hesabında 2FA aktif olmalı.
    2. https://myaccount.google.com/apppasswords → "Mail" için app password üret.
    3. .env'e GMAIL_APP_PASSWORD=<16-char> olarak yaz.

Kullanım:
    from vi.notifications import send_email
    send_email("VI Weekly: 3 candidates", "AAPL, MSFT, CL görüldü...")

Hata durumu: RuntimeError ya da smtplib exception yukarıya taşınır. Scheduler
entegrasyonunda exception'ı yakalayıp log'a düşür.
"""
from __future__ import annotations

import logging
import os
import smtplib
from dataclasses import dataclass
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional

log = logging.getLogger(__name__)

DEFAULT_SMTP_HOST: str = "smtp.gmail.com"
DEFAULT_SMTP_PORT: int = 587


@dataclass(frozen=True)
class EmailConfig:
    smtp_host: str
    smtp_port: int
    user: str
    app_password: str
    recipient: str

    @classmethod
    def from_env(cls) -> "EmailConfig":
        user = os.environ.get("GMAIL_USER", "").strip()
        app_pw = os.environ.get("GMAIL_APP_PASSWORD", "").strip()
        recipient = os.environ.get("NOTIFY_EMAIL", "").strip() or user
        if not user:
            raise RuntimeError(
                "GMAIL_USER tanımlı değil. .env dosyasına ekle."
            )
        if not app_pw:
            raise RuntimeError(
                "GMAIL_APP_PASSWORD tanımlı değil. "
                "https://myaccount.google.com/apppasswords üzerinden üret."
            )
        return cls(
            smtp_host=DEFAULT_SMTP_HOST,
            smtp_port=DEFAULT_SMTP_PORT,
            user=user,
            app_password=app_pw.replace(" ", ""),    # app password boşluklu gelebilir
            recipient=recipient,
        )


def send_email(
    subject: str,
    body: str,
    *,
    config: Optional[EmailConfig] = None,
    html: bool = False,
) -> None:
    """Subject + body ile tek email gönder.

    html=True → body HTML olarak gönderilir (renkli rapor için).
    config None → env'den yüklenir.
    """
    cfg = config or EmailConfig.from_env()

    msg = MIMEMultipart("alternative")
    msg["From"] = cfg.user
    msg["To"] = cfg.recipient
    msg["Subject"] = subject

    mime = MIMEText(body, "html" if html else "plain", "utf-8")
    msg.attach(mime)

    with smtplib.SMTP(cfg.smtp_host, cfg.smtp_port, timeout=30) as s:
        s.starttls()
        s.login(cfg.user, cfg.app_password)
        s.sendmail(cfg.user, [cfg.recipient], msg.as_string())

    log.info("Email sent: to=%s subject=%r", cfg.recipient, subject)
