"""Console entrypoint probes, doctor checks and worker alerting."""

from __future__ import annotations

import io
import ssl

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from ostium.operations import entrypoint
from ostium.operations.entrypoint import ProbeResult


def _fake_local_tls(monkeypatch, response: bytes, cert: dict | None = None):
    class FakeRaw:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class FakeTLS:
        def __init__(self):
            self.sent = b""
            self.chunks = [response, b""]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def getpeercert(self):
            return cert or {}

        def sendall(self, data):
            self.sent += data

        def recv(self, _size):
            return self.chunks.pop(0) if self.chunks else b""

    class FakeContext:
        def wrap_socket(self, raw, server_hostname=None):
            assert server_hostname == "vpn.example.com"
            return FakeTLS()

    monkeypatch.setattr(entrypoint.socket, "create_connection", lambda *args, **kwargs: FakeRaw())
    monkeypatch.setattr(entrypoint.ssl, "create_default_context", lambda: FakeContext())


def test_probe_local_tls_success(monkeypatch):
    _fake_local_tls(
        monkeypatch,
        b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n{"status":"ok","version":"0.2.18"}',
        cert={"notAfter": "Feb 16 14:15:41 2027 GMT"},
    )
    result = entrypoint.probe_local_tls("https://vpn.example.com:8443")
    assert result.ok is True
    assert result.status_code == 200
    assert result.version == "0.2.18"
    assert result.cert_days is not None


def test_probe_local_tls_http_error(monkeypatch):
    _fake_local_tls(monkeypatch, b"HTTP/1.1 502 Bad Gateway\r\n\r\n")
    result = entrypoint.probe_local_tls("https://vpn.example.com:8443")
    assert result.ok is False
    assert result.status_code == 502


def test_probe_local_tls_network_error(monkeypatch):
    def die(*args, **kwargs):
        raise OSError("connection refused")

    monkeypatch.setattr(entrypoint.socket, "create_connection", die)
    result = entrypoint.probe_local_tls("https://vpn.example.com:8443")
    assert result.ok is False
    assert "connection refused" in result.detail


def test_cert_days_ignores_invalid_date():
    assert entrypoint._cert_days({"notAfter": "not-a-date"}) is None
    assert entrypoint._cert_days({}) is None


def test_probe_local_tls_bad_status_line(monkeypatch):
    _fake_local_tls(monkeypatch, b"BROKEN\r\n\r\n")
    result = entrypoint.probe_local_tls("https://vpn.example.com:8443")
    assert result.ok is False
    assert "Unexpected HTTP response" in result.detail


def test_probe_local_tls_rejects_non_https():
    result = entrypoint.probe_local_tls("http://vpn.example.com:8443")
    assert result.ok is False
    assert "HTTPS" in result.detail


def test_probe_public_health_success(monkeypatch):
    class FakeResponse:
        status_code = 200

        def json(self):
            return {"status": "ok", "version": "0.2.18"}

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            assert url == "https://vpn.example.com:8443/healthz"
            return FakeResponse()

    monkeypatch.setattr(entrypoint.httpx, "Client", FakeClient)
    result = entrypoint.probe_public_health("https://vpn.example.com:8443")
    assert result.ok is True
    assert result.version == "0.2.18"


def test_probe_public_health_http_error(monkeypatch):
    class FakeResponse:
        status_code = 503

        def json(self):
            raise ValueError

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            return FakeResponse()

    monkeypatch.setattr(entrypoint.httpx, "Client", FakeClient)
    result = entrypoint.probe_public_health("https://vpn.example.com:8443")
    assert result.ok is False
    assert result.status_code == 503


def test_probe_public_health_rejects_http():
    result = entrypoint.probe_public_health("http://vpn.example.com:8443")
    assert result.ok is False
    assert "https://" in result.detail


def test_probe_public_health_connection_error(monkeypatch):
    class BrokenClient:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            raise entrypoint.httpx.ConnectError("dns failed")

    monkeypatch.setattr(entrypoint.httpx, "Client", BrokenClient)
    result = entrypoint.probe_public_health("https://vpn.example.com:8443")
    assert result.ok is False
    assert "dns failed" in result.detail


def test_entrypoint_status_unconfigured(monkeypatch):
    monkeypatch.setattr(entrypoint, "configured_base_url", lambda: "")
    status = entrypoint.entrypoint_status()
    assert status["configured"] is False
    assert status["ok"] is True
    assert status["local"] is None


def test_entrypoint_status_uses_cache(monkeypatch):
    from django.core.cache import cache

    cached = {"configured": True, "ok": True, "base_url": "cached", "local": {}, "public": {}}
    cache.set(entrypoint.CACHE_KEY, cached, 30)
    monkeypatch.setattr(entrypoint, "configured_base_url", lambda: (_ for _ in ()).throw(AssertionError))
    assert entrypoint.entrypoint_status() == cached


def test_entrypoint_status_configured(monkeypatch):
    monkeypatch.setattr(entrypoint, "configured_base_url", lambda: "https://vpn.example.com:8443")
    monkeypatch.setattr(
        entrypoint,
        "probe_local_tls",
        lambda base_url, **kwargs: ProbeResult(True, "local ok", 200, 5, "0.2.18", 90),
    )
    monkeypatch.setattr(
        entrypoint,
        "probe_public_health",
        lambda base_url, **kwargs: ProbeResult(True, "public ok", 200, 8, "0.2.18"),
    )
    status = entrypoint.entrypoint_status()
    assert status["configured"] is True
    assert status["ok"] is True
    assert status["host"] == "vpn.example.com"
    assert status["local"]["cert_days"] == 90


@pytest.mark.django_db
def test_doctor_reports_entrypoint_failures(monkeypatch):
    from ostium.operations.doctor import run_doctor

    entrypoint_status = {
        "configured": True,
        "ok": False,
        "base_url": "https://vpn.example.com:8443",
        "local": {"ok": False, "detail": "local down", "cert_days": 10},
        "public": {"ok": False, "detail": "public down"},
    }
    checks = run_doctor(entrypoint=entrypoint_status)
    by_name = {check["name"]: check for check in checks}
    assert by_name["Caddy TLS"]["status"] == "fail"
    assert by_name["Public console"]["status"] == "fail"
    assert by_name["Entrypoint certificate"]["status"] == "warn"


@pytest.mark.django_db
def test_worker_entrypoint_alert_and_resolve(monkeypatch, settings, tmp_path):
    from ostium.engine.worker import Worker
    from ostium.operations.models import Alert

    settings.OSTIUM_DATA_DIR = str(tmp_path)
    failed = {
        "configured": True,
        "ok": False,
        "local": {"ok": False, "detail": "local down"},
        "public": {"ok": False, "detail": "public down"},
    }
    monkeypatch.setattr("ostium.operations.entrypoint.entrypoint_status", lambda **kwargs: failed)
    worker = Worker()
    worker._check_entrypoint()
    assert not Alert.objects.filter(code="entrypoint_unhealthy").exists()
    worker._check_entrypoint()
    alert = Alert.objects.get(code="entrypoint_unhealthy")
    assert alert.level == "critical"
    assert "local down" in alert.message

    monkeypatch.setattr(
        "ostium.operations.entrypoint.entrypoint_status",
        lambda **kwargs: {"configured": True, "ok": True},
    )
    worker._check_entrypoint()
    alert.refresh_from_db()
    assert alert.resolved_at is not None


@pytest.mark.django_db
def test_entrypoint_command_json(monkeypatch):
    status = {
        "configured": True,
        "ok": True,
        "base_url": "https://vpn.example.com:8443",
        "host": "vpn.example.com",
        "local": {"ok": True, "detail": "local ok", "cert_days": 90},
        "public": {"ok": True, "detail": "public ok"},
        "detail": "entrypoint is healthy",
    }
    monkeypatch.setattr("ostium.operations.management.commands.entrypoint.entrypoint_status", lambda **kwargs: status)
    out = io.StringIO()
    call_command("entrypoint", "check", "--json", stdout=out)
    assert '"configured": true' in out.getvalue()


@pytest.mark.django_db
def test_entrypoint_command_text(monkeypatch):
    status = {
        "configured": True,
        "ok": True,
        "base_url": "https://vpn.example.com:8443",
        "host": "vpn.example.com",
        "local": {"ok": True, "detail": "local ok", "cert_days": 90},
        "public": {"ok": True, "detail": "public ok"},
        "detail": "entrypoint is healthy",
    }
    monkeypatch.setattr("ostium.operations.management.commands.entrypoint.entrypoint_status", lambda **kwargs: status)
    out = io.StringIO()
    call_command("entrypoint", "check", stdout=out)
    assert "Caddy TLS:  PASS" in out.getvalue()
    assert "Certificate: 90 days remaining" in out.getvalue()


@pytest.mark.django_db
def test_entrypoint_command_unconfigured(monkeypatch):
    monkeypatch.setattr(
        "ostium.operations.management.commands.entrypoint.entrypoint_status",
        lambda **kwargs: {
            "configured": False,
            "ok": True,
            "base_url": "",
            "host": "",
            "local": None,
            "public": None,
            "detail": "not configured",
        },
    )
    out = io.StringIO()
    call_command("entrypoint", "check", stdout=out)
    assert "not configured" in out.getvalue()


@pytest.mark.django_db
def test_entrypoint_command_failure(monkeypatch):
    monkeypatch.setattr(
        "ostium.operations.management.commands.entrypoint.entrypoint_status",
        lambda **kwargs: {
            "configured": True,
            "ok": False,
            "base_url": "https://vpn.example.com:8443",
            "local": {"ok": False, "detail": "down"},
            "public": {"ok": False, "detail": "down"},
            "detail": "entrypoint check failed",
        },
    )
    with pytest.raises(CommandError):
        call_command("entrypoint", "check", stdout=io.StringIO())


def test_entrypoint_ssl_context_uses_system_ca(monkeypatch):
    called = {}
    original = ssl.create_default_context

    def context():
        called["default"] = True
        return original()

    monkeypatch.setattr(entrypoint.ssl, "create_default_context", context)
    monkeypatch.setattr(
        entrypoint.socket,
        "create_connection",
        lambda *args, **kwargs: (_ for _ in ()).throw(OSError("no listener")),
    )
    entrypoint.probe_local_tls("https://vpn.example.com:8443")
    assert called["default"] is True
