"""Service connectivity probe tests."""

from __future__ import annotations

import json

import pytest

from ostium.operations import service_probe as probe_module
from ostium.operations.service_probe import ProbeResult, probe_payload, probe_services


class _FakeResponse:
    def __init__(self, status_code: int = 200) -> None:
        self.status_code = status_code


class _FakeClient:
    status_code = 200

    def __init__(self, **kwargs) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url):
        return _FakeResponse(type(self).status_code)


def test_probe_services_success_and_failure(monkeypatch):
    monkeypatch.setattr(probe_module.httpx, "Client", _FakeClient)
    results = probe_services(timeout=1)
    assert len(results) == len(probe_module.SERVICE_PROBES)
    assert all(item.ok for item in results)
    assert probe_payload(results)["ok"] is True

    class FailingClient(_FakeClient):
        def get(self, url):
            raise probe_module.httpx.ConnectError("blocked")

    monkeypatch.setattr(probe_module.httpx, "Client", FailingClient)
    results = probe_services(timeout=1)
    assert all(not item.ok for item in results)
    assert all("blocked" in item.detail for item in results)
    assert probe_payload(results)["ok"] is False


def test_probe_retries_once(monkeypatch):
    probe = probe_module.SERVICE_PROBES[0]
    calls = {"n": 0}

    class FlakyClient(_FakeClient):
        def get(self, url):
            calls["n"] += 1
            if calls["n"] == 1:
                raise probe_module.httpx.ConnectError("blip")
            return _FakeResponse(200)

    monkeypatch.setattr(probe_module.httpx, "Client", FlakyClient)
    result = probe_module._probe_one(probe, timeout=1)
    assert result.ok is True
    assert calls["n"] == 2


def test_probe_status_mismatch(monkeypatch):
    class BadStatusClient(_FakeClient):
        status_code = 503

    monkeypatch.setattr(probe_module.httpx, "Client", BadStatusClient)
    results = probe_services(timeout=1)
    assert all(not item.ok for item in results)
    assert all(item.http_status == 503 for item in results)


@pytest.mark.django_db
def test_service_check_command(monkeypatch, capsys):
    from django.core.management import call_command

    results = [
        ProbeResult("github", "GitHub", "https://github.com/robots.txt", True, 200, 12, "HTTP 200"),
        ProbeResult("google", "Google", "https://www.google.com/generate_204", True, 204, 8, "HTTP 204"),
    ]
    monkeypatch.setattr("ostium.operations.management.commands.service.probe_services", lambda timeout: results)
    call_command("service", "check")
    output = capsys.readouterr().out
    assert "[PASS] GitHub" in output
    assert "2/2 services reachable" in output

    call_command("service", "check", "--json")
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert len(payload["results"]) == 2


@pytest.mark.django_db
def test_services_api(api_client, monkeypatch):
    results = [
        ProbeResult("github", "GitHub", "https://github.com/robots.txt", True, 200, 12, "HTTP 200"),
        ProbeResult("google", "Google", "https://www.google.com/generate_204", True, 204, 8, "HTTP 204"),
    ]
    monkeypatch.setattr("ostium.api.views.probe_services", lambda timeout: results)
    response = api_client.get("/api/v1/services?timeout=2")
    assert response.status_code == 200
    payload = response.json()
    assert payload["ok"] is True
    assert [item["key"] for item in payload["results"]] == ["github", "google"]
    monkeypatch.setattr("ostium.api.views.probe_services", lambda timeout: [results[0], results[1]])
    assert api_client.get("/api/v1/services?timeout=nope").status_code == 200


@pytest.mark.django_db
def test_service_check_command_exits_on_failure(monkeypatch, capsys):
    from django.core.management import call_command

    results = [
        ProbeResult("github", "GitHub", "https://github.com/robots.txt", False, None, 5000, "timeout"),
    ]
    monkeypatch.setattr("ostium.operations.management.commands.service.probe_services", lambda timeout: results)
    with pytest.raises(SystemExit):
        call_command("service", "check", "--json")
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
