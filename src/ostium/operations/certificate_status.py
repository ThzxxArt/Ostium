"""Certificate renewal status for the console, doctor and CLI."""

from __future__ import annotations

import shutil
import subprocess

from django.utils import timezone

from ostium.certificates.models import Certificate


def certbot_timer_status() -> dict:
    """Read the certbot timer state when systemd is available."""

    systemctl = shutil.which("systemctl")
    if not systemctl:
        return {
            "available": False,
            "active": None,
            "detail": "systemctl is not available; certbot timer not checked.",
        }
    try:
        completed = subprocess.run(
            [systemctl, "is-active", "certbot.timer"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {
            "available": False,
            "active": None,
            "detail": f"Could not read certbot.timer: {exc}",
        }
    state = completed.stdout.strip() or completed.stderr.strip() or "unknown"
    return {
        "available": True,
        "active": state == "active",
        "detail": f"certbot.timer is {state}.",
    }


def certificate_status() -> dict:
    from .entrypoint import entrypoint_status

    now = timezone.now()
    certificates = list(Certificate.objects.all())
    entrypoint = entrypoint_status()
    local = entrypoint.get("local") if entrypoint.get("configured") else None
    return {
        "certbot": certbot_timer_status(),
        "entrypoint": {
            "configured": bool(entrypoint.get("configured")),
            "ok": bool(entrypoint.get("ok")),
            "cert_days": local.get("cert_days") if isinstance(local, dict) else None,
        },
        "inventory": {
            "total": len(certificates),
            "expired": sum(1 for cert in certificates if cert.expires_at <= now),
            "expiring_30d": sum(
                1 for cert in certificates if 0 < (cert.expires_at - now).total_seconds() <= 30 * 86400
            ),
        },
    }
