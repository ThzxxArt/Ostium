"""Portable user inventory export/import helpers.

Exports deliberately exclude UUIDs, passwords and subscription tokens. Imported
users receive fresh credentials and can reveal their subscription token later.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any

from ostium.formatting import format_bytes
from ostium.proxy.models import ProxyUser

CSV_FIELDS = (
    "name",
    "enabled",
    "quota",
    "quota_bytes",
    "quota_cycle",
    "expires_at",
    "note",
    "used_bytes",
    "last_seen_at",
    "created_at",
)


def user_row(user: ProxyUser) -> dict[str, Any]:
    return {
        "name": user.name,
        "enabled": user.enabled,
        "quota": format_bytes(user.quota_bytes, 0) if user.quota_bytes else "0",
        "quota_bytes": user.quota_bytes,
        "quota_cycle": user.quota_cycle,
        "expires_at": user.expires_at.isoformat() if user.expires_at else "",
        "note": user.note,
        "used_bytes": user.used_bytes,
        "last_seen_at": user.last_seen_at.isoformat() if user.last_seen_at else "",
        "created_at": user.created_at.isoformat() if user.created_at else "",
    }


def render_user_export(users, fmt: str) -> tuple[str, str]:
    rows = [user_row(user) for user in users]
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=2), "application/json"
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
        return buffer.getvalue(), "text/csv; charset=utf-8"
    raise ValueError("Unsupported user export format.")


def traffic_rows(user: ProxyUser, days: int) -> list[dict[str, Any]]:
    from datetime import timedelta

    from django.utils import timezone

    from ostium.proxy.models import TrafficDaily

    start = timezone.localdate() - timedelta(days=days - 1)
    rows = TrafficDaily.objects.filter(user=user, day__gte=start).order_by("day").values("day", "uplink", "downlink")
    return [
        {
            "day": row["day"].isoformat(),
            "uplink": row["uplink"] or 0,
            "downlink": row["downlink"] or 0,
            "total": (row["uplink"] or 0) + (row["downlink"] or 0),
        }
        for row in rows
    ]


def render_traffic_export(rows: list[dict[str, Any]], fmt: str) -> tuple[str, str]:
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=2), "application/json"
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=("day", "uplink", "downlink", "total"))
        writer.writeheader()
        writer.writerows(rows)
        return buffer.getvalue(), "text/csv; charset=utf-8"
    raise ValueError("Unsupported traffic export format.")


def parse_user_text(text: str, filename: str) -> list[dict[str, Any]]:
    if filename.lower().endswith(".json"):
        payload = json.loads(text)
        if not isinstance(payload, list):
            raise ValueError("JSON import must contain a list of objects.")
        return [dict(item) for item in payload if isinstance(item, dict)]
    return [dict(row) for row in csv.DictReader(io.StringIO(text))]


def read_user_rows(path: Path) -> list[dict[str, Any]]:
    return parse_user_text(path.read_text(encoding="utf-8-sig"), path.name)


def read_user_upload(uploaded) -> list[dict[str, Any]]:
    return parse_user_text(uploaded.read().decode("utf-8-sig"), uploaded.name)
