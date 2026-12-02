"""Console API keys and batch user management."""

from __future__ import annotations

import io
import json
from datetime import timedelta

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.utils import timezone

from ostium.accounts.models import ApiKey
from ostium.operations.models import AuditEvent
from ostium.proxy.models import ProxyUser
from ostium.proxy.services import create_proxy_user


@pytest.mark.django_db
def test_api_keys_page_create_and_revoke(admin_client):
    assert admin_client.get("/api-keys/").status_code == 200
    response = admin_client.post(
        "/api-keys/",
        {"action": "create", "name": "ci", "scope": "read", "expires_days": "30"},
    )
    assert response.status_code == 200
    created = response.context["created_key"]
    assert created
    key = ApiKey.objects.get(name="ci")
    assert key.prefix in created
    assert AuditEvent.objects.filter(action="api_key.created", target="ci").exists()

    response = admin_client.post("/api-keys/", {"action": "revoke", "prefix": key.prefix})
    assert response.status_code == 302
    key.refresh_from_db()
    assert key.revoked is True
    assert AuditEvent.objects.filter(action="api_key.revoked", target=key.prefix).exists()


@pytest.mark.django_db
def test_api_keys_unknown_action(admin_client):
    assert admin_client.post("/api-keys/", {"action": "nope"}).status_code == 400


@pytest.mark.django_db
def test_api_keys_page_shows_last_used_ip(admin_client, admin_user):
    key, _ = ApiKey.objects.create_key(name="monitor", scope="read", created_by=admin_user)
    ApiKey.objects.filter(pk=key.pk).update(last_used_ip="203.0.113.7")
    response = admin_client.get("/api-keys/")
    assert response.status_code == 200
    assert "203.0.113.7" in response.content.decode()


@pytest.mark.django_db
def test_user_export_console_and_audit(admin_client):
    user, token = create_proxy_user("alice", quota_bytes=1024**3)
    response = admin_client.get("/users/export/?format=csv")
    assert response.status_code == 200
    body = response.content.decode()
    assert "alice" in body
    assert token not in body
    assert "uuid" not in body.lower()
    assert AuditEvent.objects.filter(action="user.exported", detail__format="csv").exists()
    assert user.name in body


@pytest.mark.django_db
def test_user_export_cli_json(admin_user, tmp_path):
    create_proxy_user("alice")
    output = tmp_path / "users.json"
    call_command("user", "export", "--format", "json", "--output", str(output), stdout=io.StringIO())
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload[0]["name"] == "alice"
    assert "token" not in payload[0]


@pytest.mark.django_db
def test_user_import_console_preview_and_execute(admin_client):
    content = b"name,enabled,quota,quota_cycle,expires_at,note\nconsole-user,true,1G,total,,console import\n"
    upload = SimpleUploadedFile("users.csv", content, content_type="text/csv")
    response = admin_client.post("/users/import/", {"file": upload, "dry_run": "on"})
    assert response.status_code == 200
    assert response.context["outcome"].created == 1
    assert response.context["outcome"].dry_run is True
    assert not ProxyUser.objects.filter(name="console-user").exists()

    upload = SimpleUploadedFile("users.csv", content, content_type="text/csv")
    response = admin_client.post("/users/import/", {"file": upload})
    assert response.status_code == 200
    assert response.context["outcome"].created == 1
    assert ProxyUser.objects.filter(name="console-user", note="console import").exists()
    assert AuditEvent.objects.filter(action="user.imported", detail__source="console").exists()


@pytest.mark.django_db
def test_user_import_console_updates_without_rotating(admin_client):
    user, token = create_proxy_user("alice", quota_bytes=1024)
    content = b"name,enabled,quota,note\nalice,true,3G,console update\n"
    upload = SimpleUploadedFile("users.csv", content, content_type="text/csv")
    response = admin_client.post("/users/import/", {"file": upload, "update_existing": "on"})
    assert response.status_code == 200
    user.refresh_from_db()
    assert user.quota_bytes == 3 * 1024**3
    assert user.note == "console update"
    assert user.reveal_subscription_token() == token


@pytest.mark.django_db
def test_user_import_console_rejects_bad_file(admin_client):
    upload = SimpleUploadedFile("users.txt", b"name\nx\n", content_type="text/plain")
    response = admin_client.post("/users/import/", {"file": upload})
    assert response.status_code == 200
    assert b".csv" in response.content


@pytest.mark.django_db
def test_user_import_dry_run_and_create(tmp_path):
    source = tmp_path / "users.csv"
    source.write_text(
        "name,enabled,quota,quota_cycle,expires_at,note\n"
        "bob,true,10G,monthly,,imported\n"
        "carol,false,0,total,2030-01-01,disabled import\n",
        encoding="utf-8",
    )
    out = io.StringIO()
    call_command("user", "import", str(source), "--dry-run", stdout=out)
    assert "Created 2" in out.getvalue()
    assert not ProxyUser.objects.filter(name__in=("bob", "carol")).exists()

    call_command("user", "import", str(source), stdout=io.StringIO())
    assert ProxyUser.objects.filter(name="bob", note="imported").exists()
    carol = ProxyUser.objects.get(name="carol")
    assert carol.enabled is False
    assert AuditEvent.objects.filter(action="user.imported").exists()


@pytest.mark.django_db
def test_user_import_update_existing(tmp_path):
    user, _ = create_proxy_user("alice", quota_bytes=1024)
    source = tmp_path / "users.csv"
    source.write_text(
        "name,enabled,quota,quota_cycle,expires_at,note\nalice,true,2G,monthly,,updated\n", encoding="utf-8"
    )
    out = io.StringIO()
    call_command("user", "import", str(source), "--update", stdout=out)
    assert "updated 1" in out.getvalue()
    user.refresh_from_db()
    assert user.quota_bytes == 2 * 1024**3
    assert user.quota_cycle == "monthly"
    assert user.note == "updated"


@pytest.mark.django_db
def test_user_import_reports_errors(tmp_path):
    source = tmp_path / "users.csv"
    source.write_text("name,quota\nbad>name,1G\n", encoding="utf-8")
    with pytest.raises(CommandError):
        call_command("user", "import", str(source), stdout=io.StringIO())
    assert not ProxyUser.objects.filter(name="bad>name").exists()


@pytest.mark.django_db
def test_user_export_console_json(admin_client):
    create_proxy_user("alice")
    response = admin_client.get("/users/export/?format=json")
    assert response.status_code == 200
    payload = json.loads(response.content)
    assert payload[0]["name"] == "alice"


@pytest.mark.django_db
def test_user_export_respects_console_filters(admin_client):
    create_proxy_user("active")
    disabled, _ = create_proxy_user("disabled")
    disabled.disable()
    response = admin_client.get("/users/export/?format=json&status=disabled")
    payload = json.loads(response.content)
    assert [row["name"] for row in payload] == ["disabled"]


@pytest.mark.django_db
def test_user_export_cli_status(admin_user, tmp_path):
    create_proxy_user("active")
    disabled, _ = create_proxy_user("disabled")
    disabled.disable()
    output = tmp_path / "disabled.json"
    call_command(
        "user",
        "export",
        "--format",
        "json",
        "--status",
        "disabled",
        "--output",
        str(output),
        stdout=io.StringIO(),
    )
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert [row["name"] for row in payload] == ["disabled"]


@pytest.mark.django_db
def test_user_export_rejects_bad_format(admin_client):
    assert admin_client.get("/users/export/?format=yaml").status_code == 400


@pytest.mark.django_db
def test_user_export_cli_stdout(admin_user):
    create_proxy_user("alice")
    out = io.StringIO()
    call_command("user", "export", "--format", "csv", stdout=out)
    assert "alice" in out.getvalue()


@pytest.mark.django_db
def test_user_import_json_skips_existing(tmp_path):
    create_proxy_user("alice")
    source = tmp_path / "users.json"
    source.write_text(
        json.dumps(
            [
                {"name": "alice", "quota": "1G"},
                {"name": "dave", "quota": "2G", "quota_cycle": "monthly"},
            ]
        ),
        encoding="utf-8",
    )
    out = io.StringIO()
    call_command("user", "import", str(source), stdout=out)
    assert "Created 1, updated 0, skipped existing 1" in out.getvalue()
    assert ProxyUser.objects.filter(name="dave", quota_bytes=2 * 1024**3).exists()


@pytest.mark.django_db
def test_user_import_missing_and_invalid_files(tmp_path):
    with pytest.raises(CommandError):
        call_command("user", "import", str(tmp_path / "missing.csv"), stdout=io.StringIO())
    bad = tmp_path / "bad.json"
    bad.write_text('{"name": "not-a-list"}', encoding="utf-8")
    with pytest.raises(CommandError):
        call_command("user", "import", str(bad), stdout=io.StringIO())


@pytest.mark.django_db
def test_user_import_invalid_values(tmp_path):
    source = tmp_path / "users.csv"
    source.write_text(
        "name,quota,quota_cycle,expires_at,enabled\n"
        "badquota,notasize,total,,\n"
        "badcycle,1G,weekly,,\n"
        "badexpiry,1G,total,2000-01-01,\n"
        "badenabled,1G,total,,maybe\n",
        encoding="utf-8",
    )
    with pytest.raises(CommandError):
        call_command("user", "import", str(source), stdout=io.StringIO())
    assert not ProxyUser.objects.exists()


@pytest.mark.django_db
def test_api_key_create_validation(admin_client):
    response = admin_client.post(
        "/api-keys/",
        {"action": "create", "name": "", "scope": "read", "expires_days": "0"},
    )
    assert response.status_code == 200
    assert not ApiKey.objects.exists()


@pytest.mark.django_db
def test_user_bulk_enable_reset_and_no_match():
    disabled, _ = create_proxy_user("disabled")
    disabled.disable()
    call_command("user", "bulk", "--status", "disabled", "--enable", stdout=io.StringIO())
    disabled.refresh_from_db()
    assert disabled.enabled is True

    used, _ = create_proxy_user("used")
    used.used_bytes = 123
    used.save(update_fields=["used_bytes"])
    call_command("user", "bulk", "--status", "all", "--reset-usage", stdout=io.StringIO())
    used.refresh_from_db()
    assert used.used_bytes == 0

    out = io.StringIO()
    call_command("user", "bulk", "--status", "online", "--disable", stdout=out)
    assert "No matching users" in out.getvalue()


@pytest.mark.django_db
def test_user_bulk_dry_run_disable_and_delete():
    expired, _ = create_proxy_user("expired", expires_at=timezone.now() - timedelta(days=1))
    active, _ = create_proxy_user("active")
    out = io.StringIO()
    call_command("user", "bulk", "--status", "expired", "--disable", "--dry-run", stdout=out)
    assert "Would disable 1" in out.getvalue()
    expired.refresh_from_db()
    assert expired.enabled is True

    call_command("user", "bulk", "--status", "expired", "--disable", stdout=io.StringIO())
    expired.refresh_from_db()
    active.refresh_from_db()
    assert expired.enabled is False
    assert active.enabled is True

    with pytest.raises(CommandError):
        call_command("user", "bulk", "--status", "disabled", "--delete", stdout=io.StringIO())
    call_command("user", "bulk", "--status", "disabled", "--delete", "--yes", stdout=io.StringIO())
    assert not ProxyUser.objects.filter(name="expired").exists()
