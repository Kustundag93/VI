"""Bildirim kanalları (email, ileride Telegram/toast).

Şu an yalnızca email (Gmail SMTP). Kullanım:
    from vi.notifications import send_email
    send_email(subject="VI alert", body="Stale: prices 8d")
"""
from vi.notifications.email import EmailConfig, send_email

__all__ = ["EmailConfig", "send_email"]
