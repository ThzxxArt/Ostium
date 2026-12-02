"""Shared user import validation and creation."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

from django.core.exceptions import ValidationError
from django.utils import timezone

from ostium.proxy.models import ProxyUser, validate_user_name
from ostium.proxy.services import create_proxy_user, parse_size


@dataclass(slots=True)
class ImportOutcome:
    created: int = 0
    updated: int = 0
    skipped: int = 0
    errors: list[str] = field(default_factory=list)
    dry_run: bool = False


def _datetime(value: str | None):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"invalid ISO-8601 datetime: {value}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _bool(value) -> bool:
    if isinstance(value, bool):
        return value
    text = str(value).strip().lower()
    if text in {"", "1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"invalid enabled value: {value}")


def import_user_rows(rows: list[dict], *, dry_run: bool = False, update: bool = False) -> ImportOutcome:
    outcome = ImportOutcome(dry_run=dry_run)
    for index, row in enumerate(rows, start=1):
        raw_name = str(row.get("name") or "").strip()
        if not raw_name:
            outcome.errors.append(f"row {index}: missing name")
            continue
        try:
            name = validate_user_name(raw_name)
        except ValidationError as exc:
            outcome.errors.append(f"{raw_name}: {'; '.join(exc.messages)}")
            continue
        existing = ProxyUser.objects.filter(name=name).first()
        if existing is not None and not update:
            outcome.skipped += 1
            continue
        try:
            values: dict = {}
            quota_raw = row.get("quota_bytes")
            if quota_raw is None or str(quota_raw).strip() == "":
                quota_raw = row.get("quota")
            if quota_raw is not None and str(quota_raw).strip() != "":
                values["quota_bytes"] = parse_size(int(quota_raw) if str(quota_raw).isdigit() else str(quota_raw))
            if "quota_cycle" in row or "cycle" in row:
                cycle = str(row.get("quota_cycle") or row.get("cycle") or ProxyUser.QuotaCycle.TOTAL)
                if cycle not in ProxyUser.QuotaCycle.values:
                    raise ValueError(f"invalid quota cycle: {cycle}")
                values["quota_cycle"] = cycle
            if "expires_at" in row or "expires" in row:
                expires = _datetime(str(row.get("expires_at") or row.get("expires") or ""))
                if expires is not None and expires <= timezone.now():
                    raise ValueError("expiry must be in the future")
                values["expires_at"] = expires
            if "note" in row:
                values["note"] = str(row.get("note") or "")[:200]
            if "enabled" in row:
                values["enabled"] = _bool(row.get("enabled"))
        except (ValueError, TypeError) as exc:
            outcome.errors.append(f"{name}: {exc}")
            continue

        if existing is not None:
            if not dry_run:
                for key, value in values.items():
                    setattr(existing, key, value)
                existing.save(update_fields=[*values, "updated_at"])
            outcome.updated += 1
            continue

        if not dry_run:
            create_proxy_user(
                name,
                quota_bytes=values.get("quota_bytes", 0),
                quota_cycle=values.get("quota_cycle", ProxyUser.QuotaCycle.TOTAL),
                expires_at=values.get("expires_at"),
                note=values.get("note", ""),
                enabled=values.get("enabled", True),
            )
        outcome.created += 1
    return outcome
