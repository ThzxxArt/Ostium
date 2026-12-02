"""Upgrade preflight command."""

from __future__ import annotations

import io
import json

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError


@pytest.mark.django_db
def test_preflight_success(monkeypatch):
    checks = [
        {"name": "Database", "status": "pass", "detail": "ok", "fix": ""},
        {"name": "Disk space", "status": "warn", "detail": "tight", "fix": ""},
    ]
    monkeypatch.setattr("ostium.operations.management.commands.preflight.run_doctor", lambda: checks)
    out = io.StringIO()
    call_command("preflight", "--json", stdout=out)
    payload = json.loads(out.getvalue())
    assert payload["status"] == "ok"
    assert payload["pass"] == 1
    assert payload["warn"] == 1
    assert payload["fail"] == 0


@pytest.mark.django_db
def test_preflight_fails_on_fail(monkeypatch):
    checks = [{"name": "Database", "status": "fail", "detail": "down", "fix": ""}]
    monkeypatch.setattr("ostium.operations.management.commands.preflight.run_doctor", lambda: checks)
    with pytest.raises(CommandError):
        call_command("preflight", "--json", stdout=io.StringIO())


@pytest.mark.django_db
def test_preflight_strict_fails_on_warning(monkeypatch):
    checks = [{"name": "Disk space", "status": "warn", "detail": "tight", "fix": ""}]
    monkeypatch.setattr("ostium.operations.management.commands.preflight.run_doctor", lambda: checks)
    with pytest.raises(CommandError):
        call_command("preflight", "--strict", stdout=io.StringIO())


@pytest.mark.django_db
def test_preflight_text_output(monkeypatch):
    checks = [{"name": "Database", "status": "pass", "detail": "ok", "fix": ""}]
    monkeypatch.setattr("ostium.operations.management.commands.preflight.run_doctor", lambda: checks)
    out = io.StringIO()
    call_command("preflight", stdout=out)
    assert "[PASS] Database: ok" in out.getvalue()
    assert "Summary: 1 pass, 0 warn, 0 fail." in out.getvalue()
