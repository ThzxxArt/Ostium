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


def import_user_rows(rows: list[dict], *, dry_run: bool = False) -> ImportOutcome:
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
        if ProxyUser.objects.filter(name=name).exists():
            outcome.skipped += 1
            continue
        try:
            quota_raw = row.get("quota_bytes")
            if quota_raw is None or str(quota_raw).strip() == "":
                quota_raw = row.get("quota", "0")
            quota = parse_size(int(quota_raw) if str(quota_raw).isdigit() else str(quota_raw))
            cycle = str(row.get("quota_cycle") or row.get("cycle") or ProxyUser.QuotaCycle.TOTAL)
            if cycle not in ProxyUser.QuotaCycle.values:
                raise ValueError(f"invalid quota cycle: {cycle}")
            expires = _datetime(str(row.get("expires_at") or row.get("expires") or ""))
            if expires is not None and expires <= timezone.now():
                raise ValueError("expiry must be in the future")
            enabled = _bool(row.get("enabled", True))
            note = str(row.get("note") or "")[:200]
        except (ValueError, TypeError) as exc:
            outcome.errors.append(f"{name}: {exc}")
            continue
        if not dry_run:
            create_proxy_user(
                name,
                quota_bytes=quota,
                quota_cycle=cycle,
                expires_at=expires,
                note=note,
                enabled=enabled,
            )
        outcome.created += 1
    return outcome
