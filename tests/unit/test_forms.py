"""Form validation tests."""

from __future__ import annotations

import pytest
from django.forms.boundfield import BoundField

from ostium.operations.forms import InboundForm, SettingsForm, UserEditForm
from ostium.proxy.models import Inbound
from ostium.templatetags.ostium_ui import get_item


@pytest.mark.django_db
def test_user_form_parses_quota(proxy_user):
    form = UserEditForm(
        data={
            "name": "alice",
            "enabled": "on",
            "quota": "1.5G",
            "quota_cycle": "monthly",
            "note": "hello",
        },
        instance=proxy_user,
    )
    assert form.is_valid(), form.errors
    user = form.save()
    assert user.quota_bytes == int(1.5 * 1024**3)


@pytest.mark.django_db
def test_user_form_rejects_bad_quota_and_duplicate(proxy_user):
    _other, _ = __import__("ostium.proxy.services", fromlist=["create_proxy_user"]).create_proxy_user("bob")
    form = UserEditForm(data={"name": "bob", "quota": "nope", "quota_cycle": "total"}, instance=proxy_user)
    assert form.is_valid() is False
    assert "name" in form.errors
    assert "quota" in form.errors


@pytest.mark.django_db
def test_user_form_blank_quota(proxy_user):
    form = UserEditForm(
        data={"name": "alice", "quota": "", "quota_cycle": "total"},
        instance=proxy_user,
    )
    assert form.is_valid(), form.errors
    assert form.save().quota_bytes == 0


def test_user_form_expiry_input(proxy_user):
    form = UserEditForm(instance=proxy_user)
    assert form.fields["expires_at"].input_formats


@pytest.mark.django_db
def test_inbound_form_requires_certificate(inbounds):
    inbound = Inbound.objects.get(kind="hysteria2")
    form = InboundForm(data={"enabled": "on", "listen": "0.0.0.0", "port": 443}, instance=inbound)
    assert form.is_valid() is False
    assert "certificate" in form.errors


@pytest.mark.django_db
def test_inbound_form_rejects_bad_port(inbounds):
    inbound = Inbound.objects.get(kind="vless")
    form = InboundForm(data={"enabled": "on", "listen": "0.0.0.0", "port": 70000}, instance=inbound)
    assert form.is_valid() is False


def test_subscription_cache_mode_validation():
    from ostium.operations.runtime_settings import SettingValidationError, coerce_setting

    assert coerce_setting("subscription_cache_mode", "revalidate") == "revalidate"
    with pytest.raises(SettingValidationError):
        coerce_setting("subscription_cache_mode", "public")


def test_network_tuning_setting_validation():
    from ostium.operations.runtime_settings import SettingValidationError, coerce_setting

    assert coerce_setting("sniff_timeout_ms", "150") == 150
    assert coerce_setting("tcp_fast_open", True) is True
    with pytest.raises(SettingValidationError):
        coerce_setting("sniff_timeout_ms", "5")
    with pytest.raises(SettingValidationError):
        coerce_setting("sniff_timeout_ms", "2000")
    with pytest.raises(SettingValidationError):
        coerce_setting("tcp_fast_open", "yes")


@pytest.mark.django_db
def test_settings_form_validation(settings):
    form = SettingsForm(
        data={
            "server_name": "x",
            "server_dns_mode": "auto",
            "server_dns_doh_url": "http://insecure",
            "webhook_url": "http://insecure",
            "log_level": "info",
            "subscription_update_interval": "24",
            "subscription_cache_mode": "no_store",
            "sniff_timeout_ms": "100",
            "traffic_retention_days": "90",
            "audit_retention_days": "365",
            "auto_backup_keep": "7",
        }
    )
    assert form.is_valid() is False
    assert "server_dns_doh_url" in form.errors
    assert "webhook_url" in form.errors


@pytest.mark.django_db
def test_settings_form_saves(settings):
    form = SettingsForm(
        data={
            "server_name": "Unit",
            "public_host": "vpn.example.com",
            "public_base_url": "https://vpn.example.com/",
            "server_dns_mode": "udp",
            "server_dns_doh_url": "https://1.1.1.1/dns-query",
            "dns_optimistic_cache": "on",
            "tcp_fast_open": "on",
            "hysteria_ignore_client_bandwidth": "on",
            "sniff_timeout_ms": "150",
            "log_level": "debug",
            "subscription_update_interval": "12",
            "subscription_cache_mode": "revalidate",
            "traffic_retention_days": "30",
            "audit_retention_days": "90",
            "auto_backup_keep": "3",
        }
    )
    assert form.is_valid(), form.errors
    updated = form.save()
    assert "server_name" in updated
    from constance import config

    assert config.server_name == "Unit"
    assert config.public_base_url == "https://vpn.example.com"
    assert config.tcp_fast_open is True
    assert config.dns_optimistic_cache is True
    assert config.hysteria_ignore_client_bandwidth is True
    assert config.sniff_timeout_ms == 150


@pytest.mark.django_db
def test_settings_template_receives_bound_fields_with_chinese_labels():
    form = SettingsForm()
    field = get_item(form, "server_name")
    assert isinstance(field, BoundField)
    assert field.label == "服务器名称"
    assert "阻止私网出口" in form.fields["block_private_egress"].label
    assert form.fields["tcp_fast_open"].label == "启用 TCP Fast Open"
    assert form.fields["sniff_timeout_ms"].label == "协议嗅探超时（毫秒）"
    assert form.fields["dns_optimistic_cache"].label == "DNS 乐观缓存"


class _Noop:
    pass
