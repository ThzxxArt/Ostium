"""Quota alert lifecycle tests."""

from __future__ import annotations

import pytest

from ostium.operations.models import Alert
from ostium.operations.services import raise_alert
from ostium.proxy.models import ProxyUser
from ostium.proxy.services import create_proxy_user, enforce_limits


@pytest.mark.django_db
def test_quota_threshold_alerts_and_cleanup_when_unlimited():
    user, _ = create_proxy_user("alice", quota_bytes=100)
    user.used_bytes = 85
    user.save(update_fields=["used_bytes"])
    enforce_limits()
    assert Alert.objects.filter(fingerprint=f"quota:{user.pk}:80", resolved_at__isnull=True).exists()
    assert not Alert.objects.filter(fingerprint=f"quota:{user.pk}:90", resolved_at__isnull=True).exists()

    user.used_bytes = 95
    user.save(update_fields=["used_bytes"])
    enforce_limits()
    assert Alert.objects.filter(fingerprint=f"quota:{user.pk}:90", resolved_at__isnull=True).exists()

    user.quota_bytes = 0
    user.save(update_fields=["quota_bytes"])
    enforce_limits()
    assert not Alert.objects.filter(fingerprint__startswith=f"quota:{user.pk}:", resolved_at__isnull=True).exists()


@pytest.mark.django_db
def test_quota_exceeded_alert_raised_and_resolved_on_reset():
    user, _ = create_proxy_user("bob", quota_bytes=100)
    user.used_bytes = 100
    user.save(update_fields=["used_bytes"])
    assert enforce_limits() is True
    user.refresh_from_db()
    assert user.enabled is False
    assert user.disabled_reason == ProxyUser.DisabledReason.QUOTA_EXCEEDED
    alert = Alert.objects.get(fingerprint=f"quota:{user.pk}:100")
    assert alert.code == "quota_exceeded"
    assert alert.level == "critical"
    assert alert.resolved_at is None

    user.reset_usage()
    alert.refresh_from_db()
    assert alert.resolved_at is not None


@pytest.mark.django_db
def test_quota_alert_for_legacy_disabled_state_and_delete_cleanup():
    user, _ = create_proxy_user("carol", quota_bytes=100)
    user.used_bytes = 85
    user.save(update_fields=["used_bytes"])
    enforce_limits()
    assert Alert.objects.filter(fingerprint=f"quota:{user.pk}:80", resolved_at__isnull=True).exists()

    user.disable()
    assert not Alert.objects.filter(fingerprint=f"quota:{user.pk}:80", resolved_at__isnull=True).exists()

    user_id = user.pk
    ProxyUser.objects.filter(pk=user_id).update(
        enabled=False,
        disabled_reason=ProxyUser.DisabledReason.QUOTA_EXCEEDED,
    )
    enforce_limits()
    assert Alert.objects.filter(fingerprint=f"quota:{user_id}:100", resolved_at__isnull=True).exists()

    raise_alert(code="user_expiring", message="x", fingerprint=f"user_expiring:{user_id}")
    user = ProxyUser.objects.get(pk=user_id)
    user.delete()
    assert not Alert.objects.filter(fingerprint__startswith=f"quota:{user_id}:", resolved_at__isnull=True).exists()
    assert not Alert.objects.filter(fingerprint=f"user_expiring:{user_id}", resolved_at__isnull=True).exists()
