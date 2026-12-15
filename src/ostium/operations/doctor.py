"""Operational doctor: actionable, non-destructive health checks."""

from __future__ import annotations

import socket
from dataclasses import asdict, dataclass
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django_otp.plugins.otp_totp.models import TOTPDevice

from ostium import paths
from ostium.certificates.models import Certificate
from ostium.engine.dns import doh_available
from ostium.engine.supervisor import disk_free_bytes, verify_binary
from ostium.operations.models import RuntimeState
from ostium.proxy.health import check_inbounds
from ostium.proxy.models import Inbound

from .models import Alert


@dataclass(slots=True)
class Check:
    name: str
    status: str
    detail: str
    fix: str = ""


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex((host, port)) == 0


def _kernel_udp_buffer(name: str) -> int | None:
    try:
        return int(Path(f"/proc/sys/net/core/{name}").read_text(encoding="utf-8").strip())
    except OSError, ValueError:
        return None


def _kernel_tcp_tuning() -> dict[str, str]:
    values: dict[str, str] = {}
    files = {
        "congestion_control": "/proc/sys/net/ipv4/tcp_congestion_control",
        "default_qdisc": "/proc/sys/net/core/default_qdisc",
        "fastopen": "/proc/sys/net/ipv4/tcp_fastopen",
        "slow_start_after_idle": "/proc/sys/net/ipv4/tcp_slow_start_after_idle",
    }
    for key, path in files.items():
        try:
            values[key] = Path(path).read_text(encoding="utf-8").strip()
        except OSError:
            continue
    return values


def _entrypoint_checks(entrypoint: dict) -> list[Check]:
    if not entrypoint.get("configured"):
        return [
            Check(
                "Public console",
                "pass",
                "public_base_url is not configured; assuming an SSH tunnel or loopback-only console.",
            )
        ]
    local = entrypoint.get("local") or {}
    public = entrypoint.get("public") or {}
    checks = [
        Check(
            "Caddy TLS",
            "pass" if local.get("ok") else "fail",
            str(local.get("detail", "No local TLS result.")),
            "Check caddy.service and /etc/caddy/Caddyfile; Caddy must listen on 8443.",
        ),
        Check(
            "Public console",
            "pass" if public.get("ok") else "fail",
            str(public.get("detail", "No public HTTPS result.")),
            "Check DNS, the cloud firewall for TCP 8443 and the public_base_url setting.",
        ),
    ]
    days = local.get("cert_days")
    if days is not None:
        if days <= 0:
            checks.append(
                Check(
                    "Entrypoint certificate",
                    "fail",
                    f"The Caddy certificate has expired ({days} days).",
                    "Renew the certificate and reload/restart Caddy.",
                )
            )
        elif days <= 14:
            checks.append(
                Check(
                    "Entrypoint certificate",
                    "warn",
                    f"The Caddy certificate expires in {days} days.",
                    "Check certbot.timer and the Caddy certificate paths.",
                )
            )
        else:
            checks.append(Check("Entrypoint certificate", "pass", f"The Caddy certificate is valid for {days} days."))
    return checks


def _backup_checks() -> list[Check]:
    from .backup import backup_copy_status, backup_health

    health = backup_health()
    checks: list[Check] = []
    if not health["enabled"]:
        checks.append(Check("Automatic backups", "pass", "Automatic backups are disabled."))
    elif not health["password_configured"]:
        checks.append(
            Check(
                "Automatic backups",
                "fail",
                "Automatic backups are enabled but no password is configured.",
                "Set OSTIUM_BACKUP_PASSWORD or configure the password on the Settings page.",
            )
        )
    elif health["latest"] is None:
        checks.append(
            Check(
                "Automatic backups",
                "warn",
                "No automatic backup has been created yet.",
                "Wait for the worker or create a manual backup.",
            )
        )
    else:
        latest = health["latest"]
        age = health["age_hours"] or 0
        if health["missing"]:
            checks.append(
                Check(
                    "Automatic backups",
                    "fail",
                    f"Latest automatic backup file is missing: {latest.filename}",
                    "Check the backup disk mount and restore point.",
                )
            )
        elif health["stale"]:
            checks.append(
                Check(
                    "Automatic backups",
                    "warn",
                    f"Latest automatic backup is {age:.1f} hours old: {latest.filename}",
                    "Check worker logs and the automatic backup password.",
                )
            )
        else:
            checks.append(Check("Automatic backups", "pass", f"Latest automatic backup is {age:.1f} hours old."))

        if health["verify_ok"] and health["verified_recent"]:
            checks.append(Check("Backup verification", "pass", "The latest automatic backup was verified recently."))
        elif health["failed_at"] is not None:
            checks.append(
                Check(
                    "Backup verification",
                    "fail",
                    f"The latest automatic backup failed verification: {latest.filename}",
                    "Download the backup and verify it with the backup password; check the backup disk.",
                )
            )
        else:
            checks.append(
                Check(
                    "Backup verification",
                    "warn",
                    "The latest automatic backup has not been verified in the last 24 hours.",
                    "The worker retries automatic verification within five minutes.",
                )
            )

    copy = backup_copy_status()
    if not copy["configured"]:
        checks.append(
            Check(
                "Offsite copy",
                "warn",
                "OSTIUM_BACKUP_COPY_COMMAND is not configured; backups stay on this host.",
                "Configure an rclone/object-storage copy command; same-disk backups are not disaster recovery.",
            )
        )
    elif copy["last_failed"]:
        checks.append(
            Check(
                "Offsite copy",
                "warn",
                "The last offsite copy failed.",
                "Run the copy command manually and check its credentials/network.",
            )
        )
    elif copy["last_at"] is not None and copy["last_ok"]:
        checks.append(Check("Offsite copy", "pass", "The last offsite copy completed."))
    else:
        checks.append(
            Check(
                "Offsite copy",
                "warn",
                "Offsite copy is configured but no copy has completed yet.",
                "Create a backup or run ostium backup copy on the latest archive.",
            )
        )
    return checks


def run_doctor(*, entrypoint: dict | None = None) -> list[dict]:
    checks: list[Check] = []
    if entrypoint is None:
        from .entrypoint import entrypoint_status

        entrypoint = entrypoint_status()

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        checks.append(Check("Database", "pass", "Connection is healthy."))
    except Exception as exc:
        checks.append(Check("Database", "fail", str(exc), "Check OSTIUM_DB_URL and database permissions."))

    try:
        executor = MigrationExecutor(connection)
        pending = executor.migration_plan(executor.loader.graph.leaf_nodes())
        if pending:
            checks.append(Check("Migrations", "fail", f"{len(pending)} unapplied migration(s).", "Run: ostium migrate"))
        else:
            checks.append(Check("Migrations", "pass", "All migrations are applied."))
    except Exception as exc:
        checks.append(Check("Migrations", "warn", str(exc), "Run: ostium migrate"))

    try:
        paths.ensure()
        probe = paths.runtime_dir() / ".write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        checks.append(Check("Data directory", "pass", f"{paths.data_dir()} is writable."))
    except OSError as exc:
        checks.append(Check("Data directory", "fail", str(exc), "Fix ownership of the data directory."))

    free = disk_free_bytes()
    if free < 1024**3:
        checks.append(Check("Disk space", "fail", f"{free / 1024**3:.1f} GiB free.", "Free disk space."))
    elif free < 5 * 1024**3:
        checks.append(Check("Disk space", "warn", f"{free / 1024**3:.1f} GiB free.", "Plan a cleanup."))
    else:
        checks.append(Check("Disk space", "pass", f"{free / 1024**3:.1f} GiB free."))

    rmem = _kernel_udp_buffer("rmem_max")
    wmem = _kernel_udp_buffer("wmem_max")
    if rmem is None or wmem is None:
        checks.append(
            Check(
                "UDP buffers",
                "warn",
                "Could not read /proc/sys/net/core buffers.",
                "Hysteria2/QUIC may be less stable on this platform.",
            )
        )
    elif min(rmem, wmem) < 8 * 1024**2:
        checks.append(
            Check(
                "UDP buffers",
                "warn",
                f"rmem_max={rmem}, wmem_max={wmem}.",
                "Run the installer or set net.core.rmem_max/wmem_max to 16 MiB for Hysteria2.",
            )
        )
    else:
        checks.append(Check("UDP buffers", "pass", f"rmem_max={rmem}, wmem_max={wmem}."))

    tcp = _kernel_tcp_tuning()
    congestion = tcp.get("congestion_control", "")
    qdisc = tcp.get("default_qdisc", "")
    fastopen = tcp.get("fastopen", "")
    slow_start = tcp.get("slow_start_after_idle", "")
    if not congestion:
        checks.append(
            Check(
                "TCP acceleration",
                "warn",
                "Could not read /proc/sys/net/ipv4 TCP tuning.",
                "Run the installer (upgrade) or set BBR/fq/TCP Fast Open manually.",
            )
        )
    elif congestion == "bbr" and qdisc == "fq" and fastopen == "3" and slow_start == "0":
        checks.append(
            Check(
                "TCP acceleration",
                "pass",
                f"congestion_control=bbr, default_qdisc=fq, tcp_fastopen={fastopen}.",
            )
        )
    else:
        checks.append(
            Check(
                "TCP acceleration",
                "warn",
                f"congestion_control={congestion or '?'}, default_qdisc={qdisc or '?'}, "
                f"tcp_fastopen={fastopen or '?'}, slow_start_after_idle={slow_start or '?'}.",
                "Run the installer (upgrade) or write /etc/sysctl.d/99-ostium-network.conf and run sysctl --system.",
            )
        )

    ok, message = verify_binary()
    checks.append(
        Check(
            "sing-box binary",
            "pass" if ok else "fail",
            message,
            "Install the pinned sing-box binary and set OSTIUM_SINGBOX_PATH." if not ok else "",
        )
    )

    state = RuntimeState.load()
    if state.worker_alive:
        checks.append(Check("Worker heartbeat", "pass", f"Last heartbeat {state.heartbeat_age:.0f}s ago."))
    else:
        checks.append(Check("Worker heartbeat", "fail", "Worker heartbeat is stale.", "Start ostium-worker.service."))
    if state.singbox_running:
        checks.append(Check("sing-box process", "pass", f"PID {state.singbox_pid}."))
    else:
        checks.append(Check("sing-box process", "fail", "Not running.", "Check ostium-worker logs."))
    if state.last_error:
        checks.append(
            Check("Last apply", "warn", state.last_error[:400], "Fix the configuration and run ostium apply.")
        )
    else:
        checks.append(Check("Last apply", "pass", f"Revision {state.applied_revision} applied."))

    hysteria = Inbound.objects.filter(kind=Inbound.Kind.HYSTERIA2).first()
    if hysteria is not None:
        if not hysteria.enabled:
            checks.append(Check("Hysteria2", "pass", "Not enabled."))
        else:
            health = next(
                (item for item in check_inbounds(singbox_running=state.singbox_running) if item.kind == hysteria.kind),
                None,
            )
            if health is None:
                checks.append(Check("Hysteria2", "warn", "No health result."))
            else:
                status = "pass" if health.status == "ok" else "warn" if health.status == "warn" else "fail"
                checks.append(Check("Hysteria2", status, health.detail, health.fix))

    checks.append(
        Check(
            "Management port",
            "pass" if _port_open("127.0.0.1", 8000) else "warn",
            "127.0.0.1:8000 is listening." if _port_open("127.0.0.1", 8000) else "127.0.0.1:8000 is closed.",
            "Start ostium-web.service; the API/UI bind to loopback by default.",
        )
    )

    checks.extend(_entrypoint_checks(entrypoint))
    checks.extend(_backup_checks())

    if doh_available("https://1.1.1.1/dns-query"):
        checks.append(Check("DoH", "pass", "1.1.1.1 DNS-over-HTTPS is reachable."))
    else:
        checks.append(Check("DoH", "warn", "DoH probe failed.", "The worker can fall back to UDP DNS (auto mode)."))

    from .certificate_status import certbot_timer_status

    certbot = certbot_timer_status()
    if not certbot["available"]:
        checks.append(Check("Certbot timer", "pass", certbot["detail"]))
    elif certbot["active"]:
        checks.append(Check("Certbot timer", "pass", "certbot.timer is active."))
    else:
        checks.append(
            Check(
                "Certbot timer",
                "warn",
                certbot["detail"],
                "Start certbot.timer so Caddy certificates renew automatically.",
            )
        )

    soon = [cert for cert in Certificate.objects.all() if cert.days_remaining <= 30]
    if soon:
        checks.append(
            Check(
                "Certificates",
                "warn",
                ", ".join(f"{cert.domain} ({cert.days_remaining}d)" for cert in soon[:5]),
                "Renew certificates with certbot or import a new pair.",
            )
        )
    else:
        checks.append(Check("Certificates", "pass", "No certificate expires within 30 days."))

    if not TOTPDevice.objects.filter(confirmed=True).exists():
        checks.append(
            Check(
                "Two-factor authentication",
                "warn",
                "No confirmed TOTP device.",
                "Enable TOTP before exposing the console.",
            )
        )
    else:
        checks.append(Check("Two-factor authentication", "pass", "A TOTP device is configured."))

    if settings.ALLOWED_HOSTS == ["*"]:
        checks.append(
            Check(
                "ALLOWED_HOSTS",
                "warn",
                "Wildcard allowed hosts.",
                "Set OSTIUM_ALLOWED_HOSTS to the public hostname.",
            )
        )
    else:
        checks.append(Check("ALLOWED_HOSTS", "pass", ", ".join(settings.ALLOWED_HOSTS)))

    if settings.OSTIUM_REQUIRE_TOTP or settings.OSTIUM_PUBLIC_BASE_URL.startswith("https://"):
        checks.append(Check("Console exposure", "pass", "Public exposure requires TOTP and TLS."))
    else:
        checks.append(Check("Console exposure", "pass", "Console is intended for loopback or an SSH tunnel."))

    unack = Alert.objects.filter(acknowledged_at__isnull=True).count()
    checks.append(
        Check(
            "Alerts",
            "pass" if unack == 0 else "warn",
            f"{unack} unacknowledged alert(s).",
            "Review the dashboard alert list." if unack else "",
        )
    )

    return [asdict(check) for check in checks]


def doctor_summary(checks: list[dict]) -> dict:
    return {
        "pass": sum(1 for check in checks if check["status"] == "pass"),
        "warn": sum(1 for check in checks if check["status"] == "warn"),
        "fail": sum(1 for check in checks if check["status"] == "fail"),
    }
