"""Long-running data-plane worker.

The worker owns exactly one sing-box child. It observes a revision counter in
SQLite/PostgreSQL, regenerates configuration from the database, validates it
with the real binary, and applies it with rollback.
"""

from __future__ import annotations

import fcntl
import logging
import os
import signal
import threading
import time
from datetime import timedelta

from constance import config as runtime_config
from django.utils import timezone

from ostium import paths
from ostium.operations.models import RuntimeState
from ostium.operations.services import raise_alert, resolve_alert
from ostium.redaction import redact

from .config import ConfigError, check_config, generate_config, write_config
from .runtime import tail_file
from .stats import InboundStatsSampler, StatsSampler
from .supervisor import Supervisor, SupervisorError, disk_free_bytes, terminate_orphans, verify_binary

logger = logging.getLogger("ostium.engine.worker")


class Worker:
    def __init__(self) -> None:
        self.stop_event = threading.Event()
        self.supervisor = Supervisor()
        self.sampler = StatsSampler()
        self.inbound_sampler = InboundStatsSampler()
        self._lock_handle = None
        self.backoff_attempt = 0
        self.next_retry_at: float | None = None
        self.failed_revision: int | None = None
        self.entrypoint_failures = 0
        self.next_copy_retry = 0.0
        self.last_flush = 0.0
        self.maintenance_runs = 0
        self.service_failures: dict[str, int] = {}

    # -- lifecycle -------------------------------------------------------------

    def run(self) -> int:
        paths.ensure()
        if not self._acquire_lock():
            logger.error("another worker holds %s", paths.worker_lock_path())
            return 1

        ok, message = verify_binary()
        if not ok:
            raise_alert(
                code="singbox_binary_invalid",
                level="critical",
                message=f"The sing-box binary is not usable: {message}",
                fingerprint="singbox_binary_invalid",
            )
            logger.error("sing-box binary check failed: %s", message)
            self._release_lock()
            return 1

        logger.info("worker starting, %s", message)
        resolve_alert("singbox_binary_invalid")
        paths.worker_pid_path().write_text(str(os.getpid()), encoding="utf-8")
        self._install_signals()
        state = RuntimeState.load()
        state.last_error = ""
        state.save(update_fields=["last_error", "updated_at"])

        terminated = terminate_orphans()
        if terminated:
            logger.warning("terminated %d orphan sing-box process(es)", len(terminated))

        try:
            if not self._apply(force=True):
                logger.warning("initial configuration was not applied; retrying with backoff")
            self._loop()
        finally:
            self.shutdown()
        return 0

    def _install_signals(self) -> None:
        def handle(signum, frame):
            logger.info("received signal %s, stopping", signum)
            self.stop_event.set()

        signal.signal(signal.SIGTERM, handle)
        signal.signal(signal.SIGINT, handle)
        signal.signal(signal.SIGHUP, signal.SIG_IGN)

    def _loop(self) -> None:
        RuntimeState.load()
        last_heartbeat = 0.0
        last_sample = 0.0
        last_flush = 0.0
        last_limits = 0.0
        last_watchdog = 0.0
        last_maintenance = 0.0
        last_inbound_sample = 0.0

        while not self.stop_event.wait(0.25):
            now_mono = time.monotonic()
            state = (
                RuntimeState.objects.filter(pk=1)
                .values("desired_revision", "applied_revision", "singbox_running")
                .first()
            )
            if state is None:
                continue

            if state["desired_revision"] > state["applied_revision"] or not paths.config_path().exists():
                if self._retry_allowed(state["desired_revision"]):
                    self._apply()
            elif not self.supervisor.running and now_mono - last_watchdog > 30:
                self._watchdog()
                last_watchdog = now_mono

            if now_mono - last_heartbeat >= 5:
                self._heartbeat()
                last_heartbeat = now_mono

            if now_mono - last_sample >= 5:
                self.sampler.sample()
                last_sample = now_mono

            if now_mono - last_flush >= 60:
                self.sampler.flush()
                last_flush = now_mono

            if now_mono - last_inbound_sample >= 60:
                if self.inbound_sampler.sample():
                    self.inbound_sampler.flush()
                last_inbound_sample = now_mono

            if now_mono - last_limits >= 30:
                from ostium.proxy.services import enforce_limits

                # Persist before enforcing so quota state, the database and the
                # generated configuration agree on the same counters.
                self.sampler.flush()
                enforce_limits()
                last_limits = now_mono

            if now_mono - last_maintenance >= 300:
                self._maintenance()
                last_maintenance = now_mono

            if self.sampler.failures >= 60 and self.sampler.failures % 60 == 0:
                raise_alert(
                    code="stats_unavailable",
                    level="critical",
                    message="Traffic statistics have been unavailable for more than five minutes.",
                    fingerprint="stats_unavailable",
                )

    def shutdown(self) -> None:
        logger.info("worker stopping")
        try:
            if self.sampler.initialized:
                self.sampler.sample()
        except Exception:
            logger.exception("final stats sample failed")
        try:
            self.sampler.flush()
        except Exception:
            logger.exception("final stats flush failed")
        try:
            if self.inbound_sampler.initialized:
                self.inbound_sampler.sample()
            self.inbound_sampler.flush()
        except Exception:
            logger.exception("final inbound stats flush failed")
        try:
            self.supervisor.stop()
        finally:
            try:
                RuntimeState.objects.filter(pk=1).update(
                    singbox_running=False,
                    singbox_pid=None,
                    worker_heartbeat=timezone.now(),
                )
            except Exception:
                logger.exception("could not persist worker shutdown state")
            try:
                paths.worker_pid_path().unlink(missing_ok=True)
            except OSError:
                pass
            self._release_lock()

    # -- apply -----------------------------------------------------------------

    def _retry_allowed(self, desired_revision: int) -> bool:
        if self.next_retry_at is None or self.failed_revision != desired_revision:
            return True
        return time.monotonic() >= self.next_retry_at

    def _schedule_retry(self, desired_revision: int) -> None:
        self.backoff_attempt = min(self.backoff_attempt + 1, 6)
        delay = min(60, 2**self.backoff_attempt)
        self.next_retry_at = time.monotonic() + delay
        self.failed_revision = desired_revision
        logger.warning("configuration apply failed; retrying in %ss", delay)

    def _apply(self, *, force: bool = False) -> bool:
        if runtime_config.maintenance_mode:
            logger.info("maintenance mode enabled; configuration apply skipped")
            return False

        state = RuntimeState.load()
        desired = state.desired_revision
        if not force and state.applied_revision >= desired and paths.config_path().exists():
            return True

        logger.info("applying configuration revision %s", desired)
        try:
            result = generate_config(probe_dns=True)
        except ConfigError as exc:
            detail = "; ".join(exc.errors)
            self._record_failure(detail, desired)
            raise_alert(
                code="config_apply_failed",
                level="critical",
                message=f"Configuration generation failed: {detail}",
                fingerprint="config_apply_failed",
                detail={"errors": exc.errors[:20]},
            )
            self._schedule_retry(desired)
            return False

        next_path = paths.next_config_path()
        write_config(next_path, result)
        ok, output = check_config(str(self.supervisor.binary), next_path)
        if not ok:
            next_path.unlink(missing_ok=True)
            message = f"sing-box check rejected the configuration: {redact(output, max_length=1500)}"
            self._record_failure(message, desired)
            raise_alert(
                code="config_apply_failed",
                level="critical",
                message=message,
                fingerprint="config_apply_failed",
            )
            self._schedule_retry(desired)
            return False

        previous_path = paths.previous_config_path()
        config_path = paths.config_path()
        had_previous = config_path.exists()
        if had_previous:
            previous_path.write_bytes(config_path.read_bytes())
            paths.secure_file(previous_path)

        try:
            if self.sampler.initialized:
                self.sampler.sample()
            self.sampler.flush()
        except Exception:
            logger.exception("could not flush stats before restarting sing-box")
        self.supervisor.stop()
        try:
            pid = self.supervisor.start(next_path)
            time.sleep(1.0)
            if not self.supervisor.running:
                raise SupervisorError("sing-box exited immediately after startup.")
        except SupervisorError as exc:
            log_tail = redact(tail_file(paths.singbox_log_path(), max_bytes=8000)[-2000:])
            message = f"sing-box failed to start: {exc}. Log tail: {log_tail}"
            if had_previous:
                try:
                    self.supervisor.start(previous_path)
                    pid = self.supervisor.pid
                    message += " Rolled back to the previous configuration."
                except SupervisorError as rollback_exc:
                    message += f" Rollback also failed: {rollback_exc}"
                    pid = None
            else:
                pid = None
            next_path.unlink(missing_ok=True)
            self._record_failure(message, desired, pid=pid)
            raise_alert(
                code="config_apply_failed",
                level="critical",
                message=message[:2000],
                fingerprint="config_apply_failed",
            )
            self._schedule_retry(desired)
            return False

        os.replace(next_path, config_path)
        paths.secure_file(config_path)
        RuntimeState.objects.filter(pk=1).update(
            applied_revision=desired,
            config_sha256=result.sha256,
            singbox_pid=pid,
            singbox_running=True,
            singbox_started_at=timezone.now(),
            dns_mode_effective=result.effective_dns,
            last_error="",
            worker_heartbeat=timezone.now(),
        )
        resolve_alert("config_apply_failed")
        resolve_alert("singbox_down")
        self.backoff_attempt = 0
        self.next_retry_at = None
        self.failed_revision = None
        logger.info("configuration applied revision=%s sha256=%s dns=%s", desired, result.sha256, result.effective_dns)
        if result.warnings:
            for warning in result.warnings:
                logger.warning(warning)
                raise_alert(
                    code="dns_fallback",
                    level="warning",
                    message=warning,
                    fingerprint="dns_fallback",
                )
        else:
            resolve_alert("dns_fallback")
        return True

    def _record_failure(self, message: str, desired: int, *, pid: int | None = None) -> None:
        logger.error("configuration apply failed: %s", message)
        RuntimeState.load()
        RuntimeState.objects.filter(pk=1).update(
            last_error=message[:4000],
            singbox_running=self.supervisor.running,
            singbox_pid=self.supervisor.pid or pid,
            worker_heartbeat=timezone.now(),
        )

    # -- routine checks --------------------------------------------------------

    def _heartbeat(self) -> None:
        state = RuntimeState.load()
        RuntimeState.objects.filter(pk=1).update(
            worker_heartbeat=timezone.now(),
            singbox_running=self.supervisor.running,
            singbox_pid=self.supervisor.pid,
        )
        if state.last_error:
            logger.debug("last config error: %s", state.last_error[:200])

    def _watchdog(self) -> None:
        if self.supervisor.running:
            return
        logger.warning("sing-box is not running; attempting recovery")
        raise_alert(
            code="singbox_down",
            level="critical",
            message="The sing-box process is not running.",
            fingerprint="singbox_down",
        )
        config_path = paths.config_path()
        if config_path.exists():
            try:
                self.supervisor.start(config_path)
                RuntimeState.load()
                RuntimeState.objects.filter(pk=1).update(
                    singbox_running=True,
                    singbox_pid=self.supervisor.pid,
                    singbox_started_at=timezone.now(),
                )
                resolve_alert("singbox_down")
                return
            except SupervisorError as exc:
                logger.error("recovery failed: %s", exc)
        RuntimeState.mark_desired()

    def _maintenance(self) -> None:
        self.maintenance_runs += 1
        self._check_certificates()
        self._check_user_expiry()
        self._check_disk()
        self._check_entrypoint()
        self._check_backup_health()
        self._check_backup_copy()
        self._check_inbounds()
        if self.maintenance_runs % 3 == 1:
            self._check_services()
        self._retention()
        self._maybe_backup()

    def _check_entrypoint(self) -> None:
        """Alert when Caddy or the public HTTPS path stops answering."""

        from ostium.operations.entrypoint import entrypoint_status

        try:
            status = entrypoint_status(force=True)
        except Exception as exc:
            logger.exception("entrypoint check failed")
            status = {
                "configured": True,
                "ok": False,
                "local": {"ok": False, "detail": str(exc)[:300]},
                "public": {"ok": False, "detail": ""},
            }
        if not status.get("configured"):
            self.entrypoint_failures = 0
            resolve_alert("entrypoint_unhealthy")
            resolve_alert("entrypoint_certificate_expiring")
            return
        self._check_entrypoint_certificate(status)
        if status.get("ok"):
            self.entrypoint_failures = 0
            resolve_alert("entrypoint_unhealthy")
            return

        self.entrypoint_failures += 1
        if self.entrypoint_failures < 2:
            return
        local = status.get("local") or {}
        public = status.get("public") or {}
        problems = []
        if not local.get("ok"):
            problems.append(f"local TLS: {local.get('detail', 'unknown error')}")
        if not public.get("ok"):
            problems.append(f"public HTTPS: {public.get('detail', 'unknown error')}")
        message = "Console/subscription entrypoint check failed: " + "; ".join(problems)
        raise_alert(
            code="entrypoint_unhealthy",
            level="critical",
            message=message[:500],
            fingerprint="entrypoint_unhealthy",
            detail={
                "local": str(local.get("detail", ""))[:300],
                "public": str(public.get("detail", ""))[:300],
            },
        )

    def _check_entrypoint_certificate(self, status: dict) -> None:
        local = status.get("local") or {}
        days = local.get("cert_days")
        if days is None:
            return
        if days <= 0:
            raise_alert(
                code="entrypoint_certificate_expiring",
                level="critical",
                message="The Caddy entrypoint certificate has expired.",
                fingerprint="entrypoint_certificate_expiring",
                detail={"days": days},
            )
        elif days <= 14:
            raise_alert(
                code="entrypoint_certificate_expiring",
                level="warning",
                message=f"The Caddy entrypoint certificate expires in {days} days.",
                fingerprint="entrypoint_certificate_expiring",
                detail={"days": days},
            )
        else:
            resolve_alert("entrypoint_certificate_expiring")

    def _check_backup_health(self) -> None:
        """Verify the latest automatic backup and alert on stale/missing files."""

        from ostium.operations.backup import (
            backup_file_path,
            backup_health,
            get_backup_password,
            verify_backup_file,
        )
        from ostium.operations.models import AuditEvent
        from ostium.operations.services import record_audit

        health = backup_health()
        if not health["enabled"]:
            for fingerprint in ("backup_stale", "backup_missing", "backup_verify_failed"):
                resolve_alert(fingerprint)
            return
        latest = health["latest"]
        if latest is None:
            return
        if health["missing"]:
            raise_alert(
                code="backup_missing",
                level="critical",
                message=f"Latest automatic backup file is missing: {latest.filename}",
                fingerprint="backup_missing",
                detail={"filename": latest.filename},
            )
            return
        resolve_alert("backup_missing")

        if health["stale"]:
            age = health["age_hours"] or 0
            raise_alert(
                code="backup_stale",
                level="warning",
                message=f"Latest automatic backup is {age:.1f} hours old: {latest.filename}",
                fingerprint="backup_stale",
                detail={"filename": latest.filename, "age_hours": round(age, 1)},
            )
        else:
            resolve_alert("backup_stale")

        if not health["needs_verify"]:
            if health["verify_ok"]:
                resolve_alert("backup_verify_failed")
            elif health["failed_at"] is not None:
                event = (
                    AuditEvent.objects.filter(target=latest.filename, action="backup.verify_failed")
                    .order_by("-created_at")
                    .first()
                )
                error = str((event.detail or {}).get("error", ""))[:300] if event else ""
                raise_alert(
                    code="backup_verify_failed",
                    level="critical",
                    message=f"Latest automatic backup failed verification: {latest.filename}",
                    fingerprint="backup_verify_failed",
                    detail={"filename": latest.filename, "error": error},
                )
            return

        password = get_backup_password()
        if not password:
            return
        try:
            result = verify_backup_file(backup_file_path(latest.filename), password=password)
        except Exception as exc:
            record_audit(
                action="backup.verify_failed",
                target=latest.filename,
                detail={"note": "auto:worker", "source": "scheduled", "error": str(exc)[:500]},
            )
            raise_alert(
                code="backup_verify_failed",
                level="critical",
                message=f"Latest automatic backup failed verification: {latest.filename}: {exc}",
                fingerprint="backup_verify_failed",
                detail={"filename": latest.filename, "error": str(exc)[:300]},
            )
        else:
            record_audit(
                action="backup.verified",
                target=latest.filename,
                detail={
                    "note": "auto:worker",
                    "source": "scheduled",
                    "version": result["version"],
                    "certs": result["certs"],
                },
            )
            resolve_alert("backup_verify_failed")

    def _check_backup_copy(self) -> None:
        """Retry a failed offsite copy with a 30-minute backoff."""

        from ostium.operations.backup import (
            backup_copy_status,
            backup_file_path,
            backup_health,
            run_backup_copy,
        )

        health = backup_health()
        latest = health["latest"]
        if not health["enabled"] or latest is None or health["missing"]:
            return
        status = backup_copy_status()
        if not status["configured"] or not status["last_failed"]:
            if status["last_ok"]:
                resolve_alert("backup_copy_failed")
            self.next_copy_retry = 0.0
            return

        now = time.monotonic()
        if now < self.next_copy_retry:
            return
        result = run_backup_copy(backup_file_path(latest.filename))
        if result.ok:
            self.next_copy_retry = 0.0
            resolve_alert("backup_copy_failed")
            return
        self.next_copy_retry = now + 1800
        raise_alert(
            code="backup_copy_failed",
            level="warning",
            message=f"Offsite backup copy failed: {result.detail}",
            fingerprint="backup_copy_failed",
            detail={"filename": latest.filename, "error": result.detail[:300]},
        )

    def _check_inbounds(self) -> None:
        state = RuntimeState.load()
        if not state.singbox_running:
            return
        started = state.singbox_started_at
        if started and (timezone.now() - started).total_seconds() < 15:
            return
        from ostium.proxy.health import check_inbounds

        for health in check_inbounds(singbox_running=True):
            fingerprint = f"inbound_health:{health.kind}"
            if health.status != "fail":
                resolve_alert(fingerprint)
                continue
            raise_alert(
                code="inbound_unhealthy",
                level="warning",
                message=f"{health.label} 线路异常：{health.detail}",
                fingerprint=fingerprint,
                detail={"kind": health.kind, "detail": health.detail, "fix": health.fix},
            )

    def _check_services(self) -> None:
        """Probe the curated services every ~15 minutes and alert on outages."""

        from ostium.operations.service_probe import probe_services

        try:
            results = probe_services(timeout=3.0)
        except Exception:
            logger.exception("service connectivity probe failed")
            return
        for result in results:
            fingerprint = f"service_unreachable:{result.key}"
            if result.ok:
                self.service_failures.pop(result.key, None)
                resolve_alert(fingerprint)
                continue
            count = self.service_failures.get(result.key, 0) + 1
            self.service_failures[result.key] = count
            if count < 2:
                logger.warning("service probe failed (%s/2): %s: %s", count, result.label, result.detail)
                continue
            raise_alert(
                code="service_unreachable",
                level="warning",
                message=f"{result.label} connectivity probe failed: {result.detail}",
                fingerprint=fingerprint,
                detail={
                    "service": result.key,
                    "url": result.url,
                    "http_status": result.http_status,
                    "detail": result.detail[:300],
                },
            )

    def _check_certificates(self) -> None:
        from ostium.certificates.models import Certificate
        from ostium.certificates.services import refresh_status

        for certificate in Certificate.objects.all():
            refresh_status(certificate)
            expired_fingerprint = f"certificate_expired:{certificate.pk}"
            expiring_fingerprint = f"certificate_expiring:{certificate.pk}"
            if certificate.is_expired:
                resolve_alert(expiring_fingerprint)
                raise_alert(
                    code="certificate_expired",
                    level="critical",
                    message=f"Certificate for {certificate.domain} has expired.",
                    fingerprint=expired_fingerprint,
                )
            else:
                resolve_alert(expired_fingerprint)
                if certificate.days_remaining <= 30:
                    raise_alert(
                        code="certificate_expiring",
                        level="warning",
                        message=f"Certificate for {certificate.domain} expires in {certificate.days_remaining} days.",
                        fingerprint=expiring_fingerprint,
                    )
                else:
                    resolve_alert(expiring_fingerprint)

    def _check_user_expiry(self) -> None:
        from datetime import timedelta

        from ostium.operations.models import Alert
        from ostium.proxy.models import ProxyUser

        now = timezone.now()
        window = now + timedelta(days=7)
        users = list(
            ProxyUser.objects.filter(enabled=True, expires_at__gt=now, expires_at__lte=window).order_by("name")
        )
        keep: set[str] = set()
        for user in users:
            if user.expires_at is None:
                continue
            seconds = (user.expires_at - now).total_seconds()
            days = max(0, int((seconds + 86399) // 86400))
            fingerprint = f"user_expiring:{user.pk}"
            keep.add(fingerprint)
            raise_alert(
                code="user_expiring",
                level="critical" if seconds <= 86400 else "warning",
                message=f"{user.name} expires in {days} day(s).",
                fingerprint=fingerprint,
                detail={"user": user.name, "days": days},
            )
        for alert in Alert.objects.filter(code="user_expiring", resolved_at__isnull=True).exclude(fingerprint__in=keep):
            resolve_alert(alert.fingerprint)

    def _check_disk(self) -> None:
        free = disk_free_bytes()
        if free < 1024**3:
            raise_alert(
                code="disk_low",
                level="critical",
                message=f"Less than 1 GiB free under {paths.data_dir()}.",
                fingerprint="disk_low",
                detail={"free_bytes": free},
            )
        else:
            resolve_alert("disk_low")

    def _retention(self) -> None:
        from datetime import timedelta

        from ostium.operations.models import AuditEvent, Backup
        from ostium.proxy.models import InboundTrafficDaily, TrafficDaily

        traffic_days = max(1, int(runtime_config.traffic_retention_days or 90))
        audit_days = max(1, int(runtime_config.audit_retention_days or 365))
        keep = max(1, int(runtime_config.auto_backup_keep or 7))
        cutoff = timezone.localdate() - timedelta(days=traffic_days)
        TrafficDaily.objects.filter(day__lt=cutoff).delete()
        InboundTrafficDaily.objects.filter(day__lt=cutoff).delete()
        AuditEvent.objects.filter(created_at__lt=timezone.now() - timedelta(days=audit_days)).delete()
        automatic = list(Backup.objects.filter(note__startswith="auto:").order_by("-created_at", "-id"))
        for old_backup in automatic[keep:]:
            try:
                (paths.backups_dir() / old_backup.filename).unlink(missing_ok=True)
            except OSError:
                pass
            old_backup.delete()

    def _maybe_backup(self) -> None:
        if not runtime_config.auto_backup_enabled:
            return
        from ostium.operations.backup import (
            backup_file_path,
            create_backup,
            get_backup_password,
            run_backup_copy,
            verify_backup_file,
        )

        password = get_backup_password()
        if not password:
            raise_alert(
                code="backup_failed",
                level="warning",
                message="Automatic backup is enabled but no backup password is configured.",
                fingerprint="backup_failed:password",
            )
            return
        resolve_alert("backup_failed:password")

        from ostium.operations.models import Backup

        last = Backup.objects.filter(note__startswith="auto:").order_by("-created_at").first()
        if last and timezone.now() - last.created_at < timedelta(hours=23):
            return
        from ostium.operations.services import record_audit

        try:
            backup = create_backup(password=password, note="auto:worker")
        except Exception as exc:
            logger.exception("automatic backup failed")
            record_audit(
                action="backup.failed",
                detail={"note": "auto:worker", "error": str(exc)[:500]},
            )
            raise_alert(
                code="backup_failed",
                level="critical",
                message=f"Automatic backup failed: {exc}",
                fingerprint="backup_failed:run",
            )
            return

        record_audit(
            action="backup.created",
            target=backup.filename,
            detail={"note": "auto:worker", "size": backup.size},
        )
        resolve_alert("backup_failed:run")

        # A backup that cannot be decrypted is not a backup. Verify every new
        # automatic archive immediately and surface failures as an alert.
        try:
            result = verify_backup_file(backup_file_path(backup.filename), password=password)
        except Exception as exc:
            record_audit(
                action="backup.verify_failed",
                target=backup.filename,
                detail={"note": "auto:worker", "source": "post-create", "error": str(exc)[:500]},
            )
            raise_alert(
                code="backup_verify_failed",
                level="critical",
                message=f"New automatic backup failed verification: {backup.filename}: {exc}",
                fingerprint="backup_verify_failed",
                detail={"filename": backup.filename, "error": str(exc)[:300]},
            )
        else:
            record_audit(
                action="backup.verified",
                target=backup.filename,
                detail={
                    "note": "auto:worker",
                    "source": "post-create",
                    "version": result["version"],
                    "certs": result["certs"],
                },
            )
            resolve_alert("backup_verify_failed")
            copy_result = run_backup_copy(backup_file_path(backup.filename))
            if copy_result.configured:
                if copy_result.ok:
                    resolve_alert("backup_copy_failed")
                else:
                    raise_alert(
                        code="backup_copy_failed",
                        level="warning",
                        message=f"Offsite backup copy failed: {copy_result.detail}",
                        fingerprint="backup_copy_failed",
                        detail={"filename": backup.filename, "error": copy_result.detail[:300]},
                    )

    # -- locking ---------------------------------------------------------------

    def _acquire_lock(self) -> bool:
        paths.ensure()
        self._lock_handle = paths.worker_lock_path().open("a+")
        try:
            fcntl.flock(self._lock_handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._lock_handle.close()
            self._lock_handle = None
            return False
        return True

    def _release_lock(self) -> None:
        if self._lock_handle is None:
            return
        try:
            fcntl.flock(self._lock_handle.fileno(), fcntl.LOCK_UN)
        finally:
            self._lock_handle.close()
            self._lock_handle = None


def run_worker() -> int:
    return Worker().run()


__all__ = ["Worker", "run_worker"]
