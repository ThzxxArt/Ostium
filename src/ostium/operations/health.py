"""Health, readiness and Prometheus endpoints."""

from __future__ import annotations

import shutil
from datetime import timedelta

from django.db import connection
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Gauge, generate_latest

from ostium import paths
from ostium.engine.runtime import read_usage
from ostium.operations.backup import backup_copy_status, backup_health
from ostium.operations.entrypoint import entrypoint_status
from ostium.operations.models import Alert, Backup, RuntimeState
from ostium.version import __version__

REGISTRY = CollectorRegistry(auto_describe=True)
WORKER_ALIVE = Gauge("ostium_worker_alive", "1 when the data-plane worker heartbeat is fresh", registry=REGISTRY)
SINGBOX_RUNNING = Gauge("ostium_singbox_running", "1 when sing-box is running", registry=REGISTRY)
ACTIVE_USERS = Gauge("ostium_active_users", "Number of active proxy users", registry=REGISTRY)
ONLINE_USERS = Gauge("ostium_online_users", "Users with traffic in the last 60 seconds", registry=REGISTRY)
UNACK_ALERTS = Gauge("ostium_unacknowledged_alerts", "Unacknowledged alerts", registry=REGISTRY)
DISK_FREE = Gauge("ostium_disk_free_bytes", "Free bytes under the data directory", registry=REGISTRY)
BACKUP_LAST_CREATED = Gauge(
    "ostium_backup_last_created_timestamp", "Creation time of the latest automatic backup", registry=REGISTRY
)
BACKUP_LAST_VERIFIED = Gauge(
    "ostium_backup_last_verified_timestamp",
    "Last successful verification of the latest automatic backup",
    registry=REGISTRY,
)
BACKUP_VERIFY_OK = Gauge(
    "ostium_backup_verify_ok", "1 when the latest automatic backup passed verification", registry=REGISTRY
)
BACKUP_COPY_CONFIGURED = Gauge(
    "ostium_backup_copy_configured", "1 when an offsite copy command is configured", registry=REGISTRY
)
BACKUP_COPY_OK = Gauge("ostium_backup_copy_ok", "1 when the latest offsite copy succeeded", registry=REGISTRY)
BACKUP_TOTAL_BYTES = Gauge("ostium_backup_total_bytes", "Total size of registered backup archives", registry=REGISTRY)
ENTRYPOINT_CONFIGURED = Gauge("ostium_entrypoint_configured", "1 when public_base_url is configured", registry=REGISTRY)
ENTRYPOINT_OK = Gauge(
    "ostium_entrypoint_ok", "1 when the public console entrypoint probe is healthy", registry=REGISTRY
)
CERTIFICATE_EXPIRY = Gauge(
    "ostium_certificate_expires_seconds",
    "Certificate expiry as a Unix timestamp",
    ["domain"],
    registry=REGISTRY,
)
USERS_EXPIRING_7D = Gauge("ostium_users_expiring_7d", "Enabled users expiring within seven days", registry=REGISTRY)
INBOUND_TRAFFIC = Gauge(
    "ostium_inbound_traffic_bytes",
    "Traffic today by inbound kind and direction",
    ["kind", "direction"],
    registry=REGISTRY,
)


@require_GET
@never_cache
def healthz(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok", "version": __version__})


@require_GET
@never_cache
def readyz(request: HttpRequest) -> JsonResponse:
    state = RuntimeState.load()
    checks = {
        "database": True,
        "worker": state.worker_alive,
        "singbox": state.singbox_running,
    }
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except Exception:
        checks["database"] = False
    ready = checks["database"] and checks["worker"] and checks["singbox"]
    return JsonResponse(
        {
            "status": "ready" if ready else "degraded",
            "checks": checks,
            "applied_revision": state.applied_revision,
            "desired_revision": state.desired_revision,
            "last_error": state.last_error[:500] if state.last_error else "",
        },
        status=200 if ready else 503,
    )


@require_GET
@never_cache
def metrics(request: HttpRequest) -> HttpResponse:
    from ostium.certificates.models import Certificate
    from ostium.proxy.models import InboundTrafficDaily, ProxyUser

    state = RuntimeState.load()
    usage = read_usage()
    WORKER_ALIVE.set(1 if state.worker_alive else 0)
    SINGBOX_RUNNING.set(1 if state.singbox_running else 0)
    ACTIVE_USERS.set(ProxyUser.objects.filter(enabled=True).count())
    ONLINE_USERS.set(sum(1 for item in usage.get("users", {}).values() if item.get("online")))
    UNACK_ALERTS.set(Alert.objects.filter(acknowledged_at__isnull=True).count())
    try:
        DISK_FREE.set(shutil.disk_usage(paths.data_dir()).free)
    except OSError:
        DISK_FREE.set(0)

    health = backup_health()
    latest = health["latest"]
    BACKUP_LAST_CREATED.set(latest.created_at.timestamp() if latest is not None else 0)
    BACKUP_LAST_VERIFIED.set(health["verified_at"].timestamp() if health["verified_at"] is not None else 0)
    BACKUP_VERIFY_OK.set(1 if health["verify_ok"] else 0)
    copy = backup_copy_status()
    BACKUP_COPY_CONFIGURED.set(1 if copy["configured"] else 0)
    BACKUP_COPY_OK.set(1 if copy["configured"] and copy["last_ok"] else 0)
    BACKUP_TOTAL_BYTES.set(Backup.objects.aggregate(total=Sum("size"))["total"] or 0)

    entrypoint = entrypoint_status()
    ENTRYPOINT_CONFIGURED.set(1 if entrypoint["configured"] else 0)
    ENTRYPOINT_OK.set(1 if entrypoint["ok"] else 0)

    CERTIFICATE_EXPIRY.clear()
    for certificate in Certificate.objects.all():
        if certificate.expires_at is not None:
            CERTIFICATE_EXPIRY.labels(domain=certificate.domain).set(certificate.expires_at.timestamp())

    now = timezone.now()
    USERS_EXPIRING_7D.set(
        ProxyUser.objects.filter(
            enabled=True,
            expires_at__gt=now,
            expires_at__lte=now + timedelta(days=7),
        ).count()
    )

    INBOUND_TRAFFIC.clear()
    for row in (
        InboundTrafficDaily.objects.filter(day=timezone.localdate())
        .values("kind")
        .annotate(uplink=Sum("uplink"), downlink=Sum("downlink"))
    ):
        INBOUND_TRAFFIC.labels(kind=row["kind"], direction="uplink").set(row["uplink"] or 0)
        INBOUND_TRAFFIC.labels(kind=row["kind"], direction="downlink").set(row["downlink"] or 0)
    return HttpResponse(generate_latest(REGISTRY), content_type=CONTENT_TYPE_LATEST)


__all__ = ["healthz", "metrics", "readyz"]
