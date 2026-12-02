"""Public console entrypoint probes.

The management console and subscriptions share the Caddy listener on 8443.
These checks are intentionally read-only: they never change Caddy, DNS or
sing-box state. They help distinguish a broken server-side entrypoint from a
local browser/proxy/ISP problem.
"""

from __future__ import annotations

import json
import socket
import ssl
import time
from dataclasses import asdict, dataclass
from urllib.parse import urlparse

import httpx
from django.conf import settings
from django.core.cache import cache

HEALTH_PATH = "/healthz"
CACHE_KEY = "ostium:entrypoint:status"
CACHE_SECONDS = 30


@dataclass(slots=True)
class ProbeResult:
    ok: bool
    detail: str
    status_code: int = 0
    latency_ms: int = 0
    version: str = ""
    cert_days: int | None = None


def configured_base_url() -> str:
    """Return the console's public HTTPS base URL, if configured."""

    from constance import config

    value = (getattr(config, "public_base_url", "") or settings.OSTIUM_PUBLIC_BASE_URL or "").strip()
    return value.rstrip("/")


def _endpoint(base_url: str) -> tuple[str, int, str]:
    parsed = urlparse(base_url)
    host = parsed.hostname or ""
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    path = (parsed.path.rstrip("/") or "") + HEALTH_PATH
    return host, port, path


def _cert_days(cert: dict) -> int | None:
    not_after = cert.get("notAfter")
    if not not_after:
        return None
    try:
        expires = ssl.cert_time_to_seconds(not_after)
    except TypeError, ValueError:
        return None
    return int((expires - time.time()) // 86400)


def probe_local_tls(base_url: str, *, timeout: float = 2.5) -> ProbeResult:
    """Probe Caddy on loopback with the public SNI and certificate validation."""

    parsed = urlparse(base_url)
    host, port, path = _endpoint(base_url)
    if parsed.scheme != "https" or not host:
        return ProbeResult(False, "public_base_url must be an HTTPS URL with a hostname.")
    started = time.monotonic()
    context = ssl.create_default_context()
    try:
        with (
            socket.create_connection(("127.0.0.1", port), timeout=timeout) as raw,
            context.wrap_socket(raw, server_hostname=host) as tls,
        ):
            cert = tls.getpeercert() or {}
            days = _cert_days(cert)
            request = f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nConnection: close\r\n\r\n"
            tls.sendall(request.encode("ascii"))
            response = b""
            while True:
                chunk = tls.recv(4096)
                if not chunk:
                    break
                response += chunk
    except (OSError, ssl.SSLError, ValueError) as exc:
        return ProbeResult(
            False,
            f"Local TLS probe failed: {exc}",
            latency_ms=int((time.monotonic() - started) * 1000),
        )

    header, _, body = response.partition(b"\r\n\r\n")
    status_line = header.split(b"\r\n", 1)[0].decode("latin-1", "replace")
    try:
        status_code = int(status_line.split()[1])
    except IndexError, ValueError:
        return ProbeResult(
            False,
            f"Unexpected HTTP response: {status_line[:120]}",
            latency_ms=int((time.monotonic() - started) * 1000),
            cert_days=days,
        )
    version = ""
    try:
        version = str(json.loads(body.decode("utf-8")).get("version", ""))
    except UnicodeDecodeError, json.JSONDecodeError, AttributeError:
        pass
    ok = status_code == 200
    detail = f"127.0.0.1:{port} with SNI {host} returned HTTP {status_code}."
    if not ok:
        detail = f"{detail} Expected 200 from {path}."
    return ProbeResult(
        ok,
        detail,
        status_code=status_code,
        latency_ms=int((time.monotonic() - started) * 1000),
        version=version,
        cert_days=days,
    )


def probe_public_health(base_url: str, *, timeout: float = 4.0) -> ProbeResult:
    """Probe the public URL through DNS, TLS and Caddy."""

    if not base_url.startswith("https://"):
        return ProbeResult(False, "public_base_url must start with https://.")
    url = base_url.rstrip("/") + HEALTH_PATH
    started = time.monotonic()
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as client:
            response = client.get(url)
    except httpx.HTTPError as exc:
        return ProbeResult(
            False,
            f"Public HTTPS probe failed: {exc}",
            latency_ms=int((time.monotonic() - started) * 1000),
        )
    version = ""
    try:
        version = str(response.json().get("version", ""))
    except ValueError, AttributeError:
        pass
    ok = response.status_code == 200
    detail = f"{url} returned HTTP {response.status_code} in {int((time.monotonic() - started) * 1000)} ms."
    return ProbeResult(
        ok,
        detail,
        status_code=response.status_code,
        latency_ms=int((time.monotonic() - started) * 1000),
        version=version,
    )


def entrypoint_status(*, force: bool = False) -> dict:
    """Return local, public and configuration state for the console entrypoint.

    Web pages reuse a short-lived cache so a broken public path cannot add
    several seconds to every console request. CLI checks and the worker force a
    fresh probe.
    """

    if not force:
        cached = cache.get(CACHE_KEY)
        if isinstance(cached, dict):
            return cached

    base_url = configured_base_url()
    if not base_url:
        status = {
            "configured": False,
            "ok": True,
            "base_url": "",
            "host": "",
            "local": None,
            "public": None,
            "detail": "public_base_url is not configured; assuming an SSH tunnel or loopback-only console.",
        }
    else:
        host, _port, _path = _endpoint(base_url)
        local = probe_local_tls(base_url)
        public = probe_public_health(base_url)
        ok = local.ok and public.ok
        status = {
            "configured": True,
            "ok": ok,
            "base_url": base_url,
            "host": host,
            "local": asdict(local),
            "public": asdict(public),
            "detail": "entrypoint is healthy" if ok else "entrypoint check failed",
        }
    cache.set(CACHE_KEY, status, CACHE_SECONDS)
    return status
