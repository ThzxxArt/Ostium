"""Bulk proxy-user operations shared by CLI, console and API."""

from __future__ import annotations

from dataclasses import dataclass

from django.http import HttpRequest

from ostium.operations.services import record_audit

BULK_ACTIONS = {
    "enable": "批量启用",
    "disable": "批量停用",
    "reset-usage": "重置流量计数",
    "rotate-subscription": "轮换订阅 token",
    "rotate-credentials": "轮换连接凭据",
    "delete": "删除用户",
}

BULK_AUDIT_ACTIONS = {
    "enable": "user.enabled",
    "disable": "user.disabled",
    "reset-usage": "user.usage_reset",
    "rotate-subscription": "subscription.rotated",
    "rotate-credentials": "user.credentials_rotated",
    "delete": "user.deleted",
}


@dataclass(slots=True)
class BulkOutcome:
    action: str
    count: int
    dry_run: bool = False


def bulk_user_action(
    action: str,
    users,
    *,
    dry_run: bool = False,
    request: HttpRequest | None = None,
    source: str = "console",
) -> BulkOutcome:
    """Apply one bulk action to an iterable of proxy users."""

    if action not in BULK_AUDIT_ACTIONS:
        raise ValueError(f"Unknown bulk action: {action}")
    selected = list(users)
    if dry_run:
        return BulkOutcome(action=action, count=len(selected), dry_run=True)

    audit_action = BULK_AUDIT_ACTIONS[action]
    count = 0
    for user in selected:
        target = user.name
        if action == "enable":
            user.enable()
        elif action == "disable":
            user.disable()
        elif action == "reset-usage":
            user.reset_usage()
        elif action == "rotate-subscription":
            user.rotate_subscription_token()
        elif action == "rotate-credentials":
            user.rotate_credentials()
        elif action == "delete":
            user.delete()
        record_audit(action=audit_action, request=request, target=target)
        count += 1
    record_audit(
        action="user.bulk",
        request=request,
        detail={"action": action, "count": count, "source": source},
    )
    return BulkOutcome(action=action, count=count)


__all__ = [
    "BULK_ACTIONS",
    "BULK_AUDIT_ACTIONS",
    "BulkOutcome",
    "bulk_user_action",
]
