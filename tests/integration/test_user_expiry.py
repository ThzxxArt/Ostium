"""User expiry alerts and console filtering."""

from __future__ import annotations

from datetime import timedelta

import pytest
from django.utils import timezone

from ostium.engine.worker import Worker
from ostium.operations.models import Alert
from ostium.proxy.services import create_proxy_user


@pytest.mark.django_db
def test_worker_alerts_for_users_expiring_soon():
    user, _ = create_proxy_user("soon", expires_at=timezone.now() + timedelta(days=3))
    Worker()._check_user_expiry()
    alert = Alert.objects.get(code="user_expiring", fingerprint=f"user_expiring:{user.pk}")
    assert alert.level == "warning"
    assert user.name in alert.message


@pytest.mark.django_db
def test_worker_marks_expiry_within_one_day_critical():
    user, _ = create_proxy_user("today", expires_at=timezone.now() + timedelta(hours=6))
    Worker()._check_user_expiry()
    alert = Alert.objects.get(code="user_expiring", fingerprint=f"user_expiring:{user.pk}")
    assert alert.level == "critical"


@pytest.mark.django_db
def test_worker_resolves_expiry_alert_after_extension():
    user, _ = create_proxy_user("extended", expires_at=timezone.now() + timedelta(days=2))
    Worker()._check_user_expiry()
    alert = Alert.objects.get(code="user_expiring", fingerprint=f"user_expiring:{user.pk}")
    user.expires_at = timezone.now() + timedelta(days=30)
    user.save(update_fields=["expires_at"])
    Worker()._check_user_expiry()
    alert.refresh_from_db()
    assert alert.resolved_at is not None


@pytest.mark.django_db
def test_users_filter_expiring(admin_client):
    soon, _ = create_proxy_user("soon", expires_at=timezone.now() + timedelta(days=3))
    later, _ = create_proxy_user("later", expires_at=timezone.now() + timedelta(days=30))
    expired, _ = create_proxy_user("expired", expires_at=timezone.now() - timedelta(days=1))
    response = admin_client.get("/users/?status=expiring")
    assert response.status_code == 200
    names = {item.name for item in response.context["page"].object_list}
    assert soon.name in names
    assert later.name not in names
    assert expired.name not in names
