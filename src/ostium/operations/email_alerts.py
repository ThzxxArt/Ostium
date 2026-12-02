"""Email alert delivery and test messages."""

from __future__ import annotations

import json

from django.conf import settings
from django.core.mail import send_mail

from .services import record_audit


class EmailError(RuntimeError):
    pass


def alert_recipients() -> list[str]:
    from constance import config

    return [item.strip() for item in (config.alert_email_to or "").split(",") if item.strip()]


def send_alert_email(alert) -> bool:
    from constance import config

    if not config.email_enabled:
        return False
    recipients = alert_recipients()
    if not recipients:
        return False
    subject = f"[Ostium] {alert.level.upper()} {alert.code}"
    body = "\n".join(
        [
            alert.message,
            "",
            f"code: {alert.code}",
            f"level: {alert.level}",
            f"fingerprint: {alert.fingerprint}",
            f"detail: {json.dumps(alert.detail, ensure_ascii=False, sort_keys=True)}",
        ]
    )
    try:
        send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, recipients, fail_silently=False)
    except Exception:
        record_audit(
            action="email.failed",
            target=alert.code,
            detail={"fingerprint": alert.fingerprint, "level": alert.level},
        )
        return False
    record_audit(
        action="email.sent",
        target=alert.code,
        detail={"fingerprint": alert.fingerprint, "level": alert.level},
    )
    return True


def send_test_email() -> bool:
    from constance import config

    if not config.email_enabled:
        raise EmailError("Email alerts are disabled.")
    recipients = alert_recipients()
    if not recipients:
        raise EmailError("No alert email recipients are configured.")
    try:
        send_mail(
            "[Ostium] Test email",
            "This is a test email from Ostium Server.",
            settings.DEFAULT_FROM_EMAIL,
            recipients,
            fail_silently=False,
        )
    except Exception:
        record_audit(action="email.tested", detail={"delivered": False})
        return False
    record_audit(action="email.tested", detail={"delivered": True})
    return True
