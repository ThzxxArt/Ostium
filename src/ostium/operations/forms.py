"""Forms for the custom console."""

from __future__ import annotations

from django import forms
from django.conf import settings as django_settings
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from ostium.certificates.models import Certificate
from ostium.formatting import format_bytes
from ostium.proxy.models import Inbound, ProxyUser
from ostium.proxy.services import parse_size


class UserEditForm(forms.ModelForm):
    quota = forms.CharField(
        label="流量配额",
        required=False,
        help_text="例如 100G、1.5T；留空或 0 表示不限。",
    )
    expires_at = forms.DateTimeField(
        label="到期时间",
        required=False,
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        input_formats=["%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"],
        help_text="留空表示永不过期。",
    )

    class Meta:
        model = ProxyUser
        fields = ("name", "enabled", "quota_cycle", "note")
        labels = {
            "name": "用户名",
            "quota_cycle": "配额周期",
            "note": "备注",
        }
        widgets = {"note": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            # Prefer a human-readable value, but fall back to the exact byte
            # count when the formatted value would round it.
            quota = self.instance.quota_bytes
            if quota:
                rendered = format_bytes(quota, 1)
                try:
                    self.fields["quota"].initial = rendered if parse_size(rendered) == quota else str(quota)
                except ValueError:
                    self.fields["quota"].initial = str(quota)
            else:
                self.fields["quota"].initial = ""
            if self.instance.expires_at:
                self.fields["expires_at"].initial = timezone.localtime(self.instance.expires_at).strftime(
                    "%Y-%m-%dT%H:%M"
                )
        self.fields["quota_cycle"].choices = [
            (ProxyUser.QuotaCycle.TOTAL, "总量"),
            (ProxyUser.QuotaCycle.MONTHLY, "每月重置"),
        ]
        self.fields["quota"].widget.attrs.update({"placeholder": "100G", "inputmode": "text"})

    def clean_name(self) -> str:
        from ostium.proxy.models import validate_user_name

        try:
            name = validate_user_name(self.cleaned_data["name"])
        except Exception as exc:
            raise forms.ValidationError(str(exc)) from exc
        duplicate = ProxyUser.objects.filter(name=name).exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise forms.ValidationError(_("Another user already uses this name."))
        return name

    def clean_quota(self) -> int:
        value = (self.cleaned_data.get("quota") or "").strip()
        if not value:
            return 0
        try:
            return parse_size(value)
        except ValueError as exc:
            raise forms.ValidationError(_("Use a size such as 100G or 1.5T.")) from exc

    def save(self, commit: bool = True) -> ProxyUser:
        user = super().save(commit=False)
        user.quota_bytes = self.cleaned_data["quota"]
        user.expires_at = self.cleaned_data["expires_at"]
        if commit:
            user.save()
        return user


class InboundForm(forms.ModelForm):
    class Meta:
        model = Inbound
        fields = ("enabled", "listen", "port", "certificate")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["certificate"].queryset = Certificate.objects.order_by("domain")
        self.fields["certificate"].required = False
        self.fields["certificate"].empty_label = "未选择证书"

    def clean_port(self) -> int:
        port = self.cleaned_data["port"]
        if not 1 <= port <= 65535:
            raise forms.ValidationError("端口必须在 1–65535 之间。")
        return port

    def clean(self):
        cleaned = super().clean()
        enabled = cleaned.get("enabled")
        certificate = cleaned.get("certificate")
        if enabled and self.instance.needs_certificate and certificate is None:
            self.add_error("certificate", "启用这条线路前必须先分配证书。")
        if certificate is not None and not certificate.is_ready:
            self.add_error("certificate", _("The selected certificate is not ready."))
        return cleaned


class SettingsForm(forms.Form):
    PRIORITY = [
        "server_name",
        "public_host",
        "public_base_url",
        "subscription_update_interval",
        "subscription_cache_mode",
        "server_dns_mode",
        "server_dns_doh_url",
        "dns_optimistic_cache",
        "block_private_egress",
        "tcp_fast_open",
        "hysteria_ignore_client_bandwidth",
        "sniff_timeout_ms",
        "log_level",
        "maintenance_mode",
        "webhook_url",
        "webhook_secret",
        "email_enabled",
        "alert_email_to",
        "traffic_retention_days",
        "audit_retention_days",
        "auto_backup_enabled",
        "auto_backup_keep",
    ]
    LABELS = {
        "server_name": "服务器名称",
        "public_host": "公开主机名",
        "public_base_url": "公开访问地址",
        "subscription_update_interval": "订阅更新间隔（小时）",
        "subscription_cache_mode": "订阅缓存策略",
        "server_dns_mode": "服务器 DNS 模式",
        "server_dns_doh_url": "DoH 地址",
        "dns_optimistic_cache": "DNS 乐观缓存",
        "block_private_egress": "阻止私网出口",
        "tcp_fast_open": "启用 TCP Fast Open",
        "hysteria_ignore_client_bandwidth": "Hysteria2 使用 BBR 拥塞控制",
        "sniff_timeout_ms": "协议嗅探超时（毫秒）",
        "log_level": "日志级别",
        "maintenance_mode": "维护模式",
        "webhook_url": "Webhook 地址",
        "webhook_secret": "Webhook 密钥",
        "email_enabled": "启用邮件告警",
        "alert_email_to": "告警收件人",
        "traffic_retention_days": "流量记录保留天数",
        "audit_retention_days": "审计记录保留天数",
        "auto_backup_enabled": "启用自动备份",
        "auto_backup_keep": "自动备份保留份数",
    }
    HELP_TEXTS = {
        "server_name": "显示在订阅标题和控制台中的服务器名称。",
        "public_host": "订阅中点显示的公开域名或 IP，不含端口。",
        "public_base_url": "控制台公开 HTTPS 地址；使用 SSH 隧道时留空。",
        "subscription_update_interval": "客户端两次拉取订阅之间的间隔，1–720 小时。",
        "subscription_cache_mode": "no_store 最严格；revalidate 允许客户端私有缓存并用 ETag 重新验证。",
        "server_dns_mode": "auto 探测 DoH 失败时回退 UDP；doh 失败拒绝应用；udp 不探测。",
        "server_dns_doh_url": "数据面使用的 DNS-over-HTTPS 地址，必须是 HTTPS。",
        "dns_optimistic_cache": "缓存过期后先返回旧解析并后台刷新，降低 DoH 抖动带来的首连延迟。",
        "block_private_egress": "阻止 RFC1918、CGNAT、回环、链路本地和云 metadata 目标。",
        "tcp_fast_open": "为 TCP 监听、直连出站和生成的客户端配置启用 TCP Fast Open（需内核支持）。",
        "hysteria_ignore_client_bandwidth": (
            "开启后 Hysteria2 会让客户端改用 BBR 而不是 Hysteria 拥塞控制；适合链路稳定、希望更公平的场景。"
        ),
        "sniff_timeout_ms": "协议嗅探等待时间，20–1000 毫秒；越短首包延迟越低，越容易在慢速链路上漏判协议。",
        "log_level": "sing-box 日志级别：trace、debug、info、warn、error。",
        "maintenance_mode": "暂停配置应用，并在控制台显示维护横幅。",
        "webhook_url": "可选的告警 Webhook，必须是 HTTPS。",
        "webhook_secret": "用于 HMAC-SHA256 签名；留空保持当前密钥。",
        "email_enabled": "通过 OSTIUM_EMAIL_URL 配置的邮件后端发送告警。",
        "alert_email_to": "逗号分隔的收件人地址。",
        "traffic_retention_days": "每日流量历史保留天数。",
        "audit_retention_days": "审计事件保留天数。",
        "auto_backup_enabled": "每天自动创建加密备份。",
        "auto_backup_keep": "自动备份保留份数。",
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from constance import config

        for key in self.PRIORITY:
            definition = django_settings.CONSTANCE_CONFIG.get(key)
            if definition is None:
                continue
            _default, _help_text, value_type = definition
            initial = getattr(config, key)
            label = self.LABELS.get(key, key.replace("_", " ").capitalize())
            help_text = self.HELP_TEXTS.get(key, "")
            if value_type is bool:
                field = forms.BooleanField(label=label, required=False, initial=bool(initial), help_text=help_text)
            elif value_type is int:
                field = forms.IntegerField(label=label, initial=int(initial), help_text=help_text)
            elif key == "server_dns_mode":
                field = forms.ChoiceField(
                    label=label,
                    initial=initial,
                    choices=[("auto", "自动（探测 DoH）"), ("doh", "仅 DoH"), ("udp", "仅 UDP")],
                    help_text=help_text,
                )
            elif key == "subscription_cache_mode":
                field = forms.ChoiceField(
                    label=label,
                    initial=initial,
                    choices=[("no_store", "严格 no-store"), ("revalidate", "私有缓存 + ETag")],
                    help_text=help_text,
                )
            elif key in {"webhook_secret"}:
                field = forms.CharField(
                    label=label,
                    initial="",
                    required=False,
                    widget=forms.PasswordInput(render_value=False),
                    help_text=help_text,
                )
            elif key == "log_level":
                field = forms.ChoiceField(
                    label=label,
                    initial=initial,
                    choices=[(level, level) for level in ("trace", "debug", "info", "warn", "error")],
                    help_text=help_text,
                )
            else:
                field = forms.CharField(label=label, initial=initial, required=False, help_text=help_text)
            self.fields[key] = field

    def clean(self):
        from ostium.operations.runtime_settings import SettingValidationError, coerce_setting

        cleaned = super().clean()
        for key, value in list(cleaned.items()):
            if key == "webhook_secret" and not value:
                continue
            try:
                cleaned[key] = coerce_setting(key, value)
            except SettingValidationError as exc:
                self.add_error(key, str(exc))
        return cleaned

    def save(self) -> list[str]:
        from constance import config

        updated = []
        for key in self.fields:
            value = self.cleaned_data.get(key)
            if key == "webhook_secret" and not value:
                continue
            setattr(config, key, value)
            updated.append(key)
        return updated


class UserImportForm(forms.Form):
    file = forms.FileField(label="CSV / JSON 文件", help_text="支持用户导出文件；最大 5 MiB。")
    dry_run = forms.BooleanField(
        label="仅预览，不写入",
        required=False,
        initial=True,
        help_text="先预览将创建、跳过和错误的行；确认后再取消勾选并重新提交。",
    )
    update_existing = forms.BooleanField(
        label="更新已存在用户",
        required=False,
        initial=False,
        help_text="开启后会更新配额、周期、到期、备注和启用状态；不会轮换凭据或 token。",
    )

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if uploaded.size > 5 * 1024 * 1024:
            raise forms.ValidationError("文件不能超过 5 MiB。")
        if not uploaded.name.lower().endswith((".csv", ".json")):
            raise forms.ValidationError("只支持 .csv 或 .json。")
        return uploaded


class BackupForm(forms.Form):
    password = forms.CharField(
        label="备份密码",
        min_length=12,
        max_length=256,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="至少 12 位。请另外保存到密码管理器；丢失后无法解密备份。",
    )
    note = forms.CharField(label="备注", max_length=200, required=False)


class BackupVerifyForm(forms.Form):
    password = forms.CharField(
        label="备份密码",
        required=False,
        max_length=256,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password", "placeholder": "留空使用自动备份密码"}),
        help_text="只用于本次验证，不会写入数据库、审计或日志。",
    )


class BackupPasswordForm(forms.Form):
    password = forms.CharField(
        label="自动备份密码",
        min_length=12,
        max_length=256,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
        help_text="至少 12 位。只写入服务器上的 0600 密码文件，不进入数据库或备份文件。",
    )
    confirm = forms.CharField(
        label="确认密码",
        min_length=12,
        max_length=256,
        widget=forms.PasswordInput(attrs={"autocomplete": "new-password"}),
    )

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("password") != cleaned.get("confirm"):
            self.add_error("confirm", "两次输入的密码不一致。")
        return cleaned
