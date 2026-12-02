"""Audit event serialization for console and CLI exports."""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable

from .models import AuditEvent


def audit_rows(events: Iterable[AuditEvent]) -> list[dict]:
    rows = []
    for event in events:
        rows.append(
            {
                "created_at": event.created_at.isoformat(),
                "action": event.action,
                "actor": event.actor.username if event.actor is not None else "system",
                "target": event.target,
                "ip": event.ip or "",
                "user_agent": event.user_agent,
                "detail": event.detail,
            }
        )
    return rows


def render_audit_export(events: Iterable[AuditEvent], fmt: str) -> tuple[str, str]:
    """Return ``(body, content_type)`` for csv or json."""

    rows = audit_rows(events)
    if fmt == "json":
        return json.dumps(rows, ensure_ascii=False, indent=2), "application/json"
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.DictWriter(
            buffer,
            fieldnames=("created_at", "action", "actor", "target", "ip", "user_agent", "detail"),
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({**row, "detail": json.dumps(row["detail"], ensure_ascii=False, sort_keys=True)})
        return buffer.getvalue(), "text/csv; charset=utf-8"
    raise ValueError("Unsupported audit export format.")
