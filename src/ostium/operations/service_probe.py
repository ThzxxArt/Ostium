"""Connectivity probes for high-traffic developer, AI and media services."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass

import httpx


@dataclass(frozen=True, slots=True)
class ServiceProbe:
    key: str
    label: str
    url: str
    expected_statuses: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ProbeResult:
    key: str
    label: str
    url: str
    ok: bool
    http_status: int | None
    latency_ms: int | None
    detail: str


SERVICE_PROBES: tuple[ServiceProbe, ...] = (
    ServiceProbe("github", "GitHub", "https://github.com/robots.txt", (200,)),
    ServiceProbe("google", "Google", "https://www.google.com/generate_204", (200, 204)),
    ServiceProbe("huggingface", "Hugging Face", "https://huggingface.co/robots.txt", (200,)),
    ServiceProbe("youtube", "YouTube", "https://www.youtube.com/robots.txt", (200,)),
    ServiceProbe("npm", "NPM", "https://registry.npmjs.org/-/ping", (200,)),
    ServiceProbe("pypi", "PyPI", "https://pypi.org/robots.txt", (200,)),
    ServiceProbe("dockerhub", "Docker Hub", "https://registry-1.docker.io/v2/", (200, 401)),
)


def _probe_one(probe: ServiceProbe, *, timeout: float) -> ProbeResult:
    started = time.monotonic()
    try:
        with httpx.Client(
            timeout=timeout,
            follow_redirects=True,
            headers={"User-Agent": "ostium-service-probe/1.0"},
        ) as client:
            response = client.get(probe.url)
        latency = round((time.monotonic() - started) * 1000)
        return ProbeResult(
            key=probe.key,
            label=probe.label,
            url=probe.url,
            ok=response.status_code in probe.expected_statuses,
            http_status=response.status_code,
            latency_ms=latency,
            detail=f"HTTP {response.status_code}",
        )
    except httpx.HTTPError as exc:
        latency = round((time.monotonic() - started) * 1000)
        return ProbeResult(
            key=probe.key,
            label=probe.label,
            url=probe.url,
            ok=False,
            http_status=None,
            latency_ms=latency,
            detail=str(exc)[:200],
        )


def probe_services(*, timeout: float = 5.0) -> list[ProbeResult]:
    """Probe all curated services concurrently in a stable order."""

    timeout = min(30.0, max(1.0, timeout))
    with ThreadPoolExecutor(max_workers=len(SERVICE_PROBES)) as executor:
        futures = [executor.submit(_probe_one, probe, timeout=timeout) for probe in SERVICE_PROBES]
        return [future.result() for future in futures]


def probe_payload(results: list[ProbeResult]) -> dict:
    return {
        "ok": all(item.ok for item in results),
        "results": [asdict(item) for item in results],
    }


__all__ = ["SERVICE_PROBES", "ProbeResult", "ServiceProbe", "probe_payload", "probe_services"]
