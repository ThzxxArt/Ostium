"""Aurora console views."""

from __future__ import annotations

import re
import shutil
import time
import uuid
from datetime import timedelta
from urllib.parse import urlencode

import psutil
from django.conf import settings
from django.contrib import messages
from django.contrib.admin.views.decorators import staff_member_required
from django.core.paginator import Paginator
from django.db import connection
from django.db.models import Sum
from django.http import FileResponse, Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from django_otp.plugins.otp_totp.models import TOTPDevice
from django_q.models import Task

from ostium import paths
from ostium.accounts.forms import ApiKeyForm
from ostium.accounts.models import ApiKey
from ostium.certificates.forms import CertificateImportForm
from ostium.certificates.models import Certificate
from ostium.certificates.services import import_certificate
from ostium.engine.clash import ClashClient, ClashError
from ostium.engine.runtime import read_usage, tail_file
from ostium.engine.supervisor import binary_version, disk_free_bytes
from ostium.formatting import format_bytes
from ostium.operations.audit_export import render_audit_export
from ostium.operations.backup import (
    BackupError,
    backup_file_path,
    backup_overview,
    backup_password_source,
    clear_backup_password,
    create_backup,
    delete_backup,
    get_backup_password,
    run_backup_copy,
    save_backup_password,
    verify_backup_file,
)
from ostium.operations.certificate_status import certificate_status
from ostium.operations.diagnostics import build_diagnostics
from ostium.operations.doctor import doctor_summary, run_doctor
from ostium.operations.entrypoint import entrypoint_status
from ostium.operations.forms import (
    BackupForm,
    BackupPasswordForm,
    BackupVerifyForm,
    InboundForm,
    SettingsForm,
    UserEditForm,
    UserImportForm,
)
from ostium.operations.models import Alert, AuditEvent, Backup, RuntimeState
from ostium.operations.services import record_audit
from ostium.operations.user_bulk import BULK_ACTIONS, BULK_AUDIT_ACTIONS, bulk_user_action
from ostium.operations.user_data import (
    read_user_upload,
    render_traffic_export,
    render_user_export,
    traffic_rows,
)
from ostium.operations.user_import import import_user_rows
from ostium.proxy.health import check_inbounds, pick_random_port, pick_reality_target
from ostium.proxy.models import Inbound, InboundTrafficDaily, ProxyUser, TrafficDaily
from ostium.proxy.services import filter_users, mark_dirty
from ostium.subscriptions.checks import check_subscription
from ostium.subscriptions.endpoints import build_endpoints
from ostium.subscriptions.service_catalog import DIRECT_MIRROR_DOMAINS, SERVICE_GROUPS
from ostium.subscriptions.services import (
    masked_token,
    public_host,
    qr_data_uri,
    subscription_links,
    subscription_url,
    userinfo_header,
)
from ostium.version import BUILD_COMMIT, BUILD_DATE, __version__


def _page(request, queryset, per_page: int = 20):
    return Paginator(queryset, per_page).get_page(request.GET.get("page"))


def _fill_series(days: int, *, user: ProxyUser | None = None) -> list[dict]:
    start = timezone.localdate() - timedelta(days=days - 1)
    queryset = TrafficDaily.objects.filter(day__gte=start)
    if user is not None:
        queryset = queryset.filter(user=user)
    rows = queryset.values("day").annotate(uplink=Sum("uplink"), downlink=Sum("downlink")).order_by("day")
    by_day = {row["day"]: row for row in rows}
    series = []
    for offset in range(days):
        day = start + timedelta(days=offset)
        row = by_day.get(day, {"uplink": 0, "downlink": 0})
        series.append(
            {
                "day": day.isoformat(),
                "label": day.strftime("%m-%d"),
                "uplink": row["uplink"] or 0,
                "downlink": row["downlink"] or 0,
            }
        )
    return series


@staff_member_required(login_url="accounts:login")
def dashboard(request):
    state = RuntimeState.load()
    usage = read_usage()
    now = timezone.now()
    today_totals = TrafficDaily.objects.filter(day=timezone.localdate()).aggregate(
        up=Sum("uplink"), down=Sum("downlink")
    )
    inbound_today = {
        row["kind"]: (row["uplink"] or 0) + (row["downlink"] or 0)
        for row in InboundTrafficDaily.objects.filter(day=timezone.localdate())
        .values("kind")
        .annotate(uplink=Sum("uplink"), downlink=Sum("downlink"))
    }
    inbound_total = sum(inbound_today.values())
    inbound_labels = dict(Inbound.Kind.choices)
    inbound_share = [
        {
            "kind": kind,
            "label": label,
            "total": inbound_today.get(kind, 0),
            "percent": round(inbound_today.get(kind, 0) * 100 / inbound_total, 1) if inbound_total else 0,
        }
        for kind, label in inbound_labels.items()
    ]
    online_users = list(ProxyUser.objects.filter(last_seen_at__gte=now - timedelta(seconds=60)))
    top_online = []
    for user in online_users:
        item = usage.get("users", {}).get(user.name, {})
        top_online.append(
            {
                "user": user,
                "uplink_rate": item.get("uplink_rate", 0),
                "downlink_rate": item.get("downlink_rate", 0),
            }
        )
    top_online.sort(key=lambda item: item["uplink_rate"] + item["downlink_rate"], reverse=True)
    total_uplink_rate = sum(item.get("uplink_rate", 0) for item in usage.get("users", {}).values())
    total_downlink_rate = sum(item.get("downlink_rate", 0) for item in usage.get("users", {}).values())

    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        db_ok = True
    except Exception:
        db_ok = False
    free = disk_free_bytes()
    certificates = list(Certificate.objects.all())
    soon = sorted([cert for cert in certificates if cert.days_remaining <= 30], key=lambda c: c.expires_at)
    health = [
        {
            "name": "Database",
            "status": "pass" if db_ok else "fail",
            "detail": settings.DATABASES["default"]["ENGINE"].rsplit(".", 1)[-1],
        },
        {
            "name": "Worker",
            "status": "pass" if state.worker_alive else "fail",
            "detail": f"heartbeat {state.heartbeat_age:.0f}s" if state.heartbeat_age is not None else "no heartbeat",
        },
        {
            "name": "sing-box",
            "status": "pass" if state.singbox_running else "fail",
            "detail": f"PID {state.singbox_pid}" if state.singbox_pid else "stopped",
        },
        {
            "name": "Disk",
            "status": "pass" if free > 1024**3 else "fail",
            "detail": f"{format_bytes(free)} free",
        },
        {
            "name": "Statistics",
            "status": "pass" if usage.get("stats_ok") else "warn",
            "detail": "live" if usage.get("stats_ok") else "unavailable",
        },
        {
            "name": "Certificates",
            "status": "warn" if soon else "pass",
            "detail": f"{len(soon)} expiring" if soon else "all healthy",
        },
    ]
    from constance import config as runtime_config

    enabled_inbounds = list(Inbound.objects.filter(enabled=True))
    cert_inbounds = [item for item in enabled_inbounds if item.needs_certificate]
    certificate_ready = all(item.certificate and item.certificate.is_ready for item in cert_inbounds)
    backup_ready = bool(get_backup_password()) and bool(runtime_config.auto_backup_enabled)
    onboarding = [
        {
            "key": "users",
            "title": "创建第一个代理用户",
            "detail": "还没有代理用户" if not ProxyUser.objects.exists() else "已有代理用户",
            "done": ProxyUser.objects.exists(),
            "url": reverse("console:user_create"),
        },
        {
            "key": "inbounds",
            "title": "启用至少一条线路",
            "detail": f"已启用 {len(enabled_inbounds)} 条" if enabled_inbounds else "四条线路都未启用",
            "done": bool(enabled_inbounds),
            "url": reverse("console:inbounds"),
        },
        {
            "key": "certificate",
            "title": "线路证书就绪",
            "detail": "当前无需证书"
            if not cert_inbounds
            else ("证书已就绪" if certificate_ready else "有线路缺少可用证书"),
            "done": certificate_ready,
            "url": reverse("console:certificates"),
        },
        {
            "key": "backup",
            "title": "启用加密备份",
            "detail": "设置备份密码并开启自动备份" if not backup_ready else "自动备份已开启",
            "done": backup_ready,
            "url": reverse("console:settings") + "#maintenance",
        },
        {
            "key": "webhook",
            "title": "配置告警 Webhook",
            "detail": "告警目前只显示在控制台" if not runtime_config.webhook_url else "Webhook 已配置",
            "done": bool(runtime_config.webhook_url),
            "url": reverse("console:settings") + "#notifications",
        },
        {
            "key": "totp",
            "title": "启用两步验证",
            "detail": "管理员已绑定 TOTP"
            if TOTPDevice.objects.filter(user=request.user, confirmed=True).exists()
            else "尚未绑定 TOTP",
            "done": TOTPDevice.objects.filter(user=request.user, confirmed=True).exists(),
            "url": reverse("accounts:totp_setup"),
        },
    ]
    onboarding_done = sum(1 for item in onboarding if item["done"])

    context = {
        "active_nav": "dashboard",
        "state": state,
        "onboarding": onboarding,
        "onboarding_done": onboarding_done,
        "onboarding_total": len(onboarding),
        "onboarding_incomplete": onboarding_done < len(onboarding),
        "usage": usage,
        "online_count": len(online_users),
        "users_total": ProxyUser.objects.count(),
        "users_enabled": ProxyUser.objects.filter(enabled=True).count(),
        "today_uplink": today_totals["up"] or 0,
        "today_downlink": today_totals["down"] or 0,
        "today_total": (today_totals["up"] or 0) + (today_totals["down"] or 0),
        "total_uplink_rate": total_uplink_rate,
        "total_downlink_rate": total_downlink_rate,
        "series": _fill_series(7),
        "inbound_share": inbound_share,
        "top_online": top_online[:5],
        "health": health,
        "alerts": Alert.objects.filter(acknowledged_at__isnull=True)[:5],
        "jobs": Task.objects.all().order_by("-started")[:5],
        "certificates_soon": soon[:3],
        "uptime_seconds": (now - state.singbox_started_at).total_seconds() if state.singbox_started_at else None,
        "pending_apply": state.desired_revision > state.applied_revision,
    }
    return render(request, "console/dashboard.html", context)


@staff_member_required(login_url="accounts:login")
def users(request):
    queryset = ProxyUser.objects.all()
    query = request.GET.get("q", "").strip()
    status = request.GET.get("status", "all")
    now = timezone.now()
    queryset = filter_users(queryset, query=query, status=status, now=now)

    sort = request.GET.get("sort", "name")
    sort_map = {
        "name": "name",
        "-name": "-name",
        "used": "used_bytes",
        "-used": "-used_bytes",
        "created": "created_at",
        "-created": "-created_at",
        "seen": "last_seen_at",
        "-seen": "-last_seen_at",
    }
    queryset = queryset.order_by(sort_map.get(sort, "name"))
    page = _page(request, queryset)
    usage = read_usage().get("users", {})
    for user in page:
        user.live = usage.get(user.name, {})
    return render(
        request,
        "console/users.html",
        {
            "active_nav": "users",
            "page": page,
            "query": query,
            "status": status,
            "sort": sort,
            "total": queryset.count(),
            "inbounds": Inbound.objects.filter(enabled=True),
            "bulk_actions": list(BULK_ACTIONS.items()),
        },
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["POST"])
def users_bulk(request):
    action = request.POST.get("action", "")
    if action not in BULK_AUDIT_ACTIONS:
        messages.error(request, "未知的批量操作。")
        return redirect(reverse("console:users"))
    ids: list[uuid.UUID] = []
    for raw in request.POST.getlist("user_ids"):
        try:
            ids.append(uuid.UUID(str(raw)))
        except ValueError, TypeError, AttributeError:
            continue
    users = list(ProxyUser.objects.filter(pk__in=ids).order_by("name")) if ids else []
    if not users:
        messages.warning(request, "请先勾选至少一个用户。")
    else:
        outcome = bulk_user_action(action, users, request=request, source="console")
        messages.success(request, f"已对 {outcome.count} 个用户执行「{BULK_ACTIONS[action]}」。")
    params = {key: value for key in ("status", "q", "page") if (value := request.POST.get(key, "").strip())}
    target = reverse("console:users")
    if params:
        target += "?" + urlencode(params)
    return redirect(target)


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET"])
def users_export(request):
    fmt = request.GET.get("format", "csv")
    if fmt not in {"csv", "json"}:
        return HttpResponseBadRequest("Unknown export format.")
    queryset = filter_users(
        ProxyUser.objects.all(),
        query=request.GET.get("q", "").strip(),
        status=request.GET.get("status", "all"),
    )
    users = list(queryset.order_by("name"))
    body, content_type = render_user_export(users, fmt)
    record_audit(
        action="user.exported",
        request=request,
        detail={"format": fmt, "count": len(users)},
    )
    response = HttpResponse(body, content_type=content_type)
    timestamp = timezone.now().strftime("%Y%m%d-%H%M%S")
    response["Content-Disposition"] = f'attachment; filename="ostium-users-{timestamp}.{fmt}"'
    return response


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET"])
def user_traffic_export(request, user_id):
    user = get_object_or_404(ProxyUser, pk=user_id)
    fmt = request.GET.get("format", "csv")
    if fmt not in {"csv", "json"}:
        return HttpResponseBadRequest("Unknown export format.")
    try:
        days = min(365, max(1, int(request.GET.get("days", 30))))
    except ValueError:
        days = 30
    rows = traffic_rows(user, days)
    body, content_type = render_traffic_export(rows, fmt)
    record_audit(
        action="user.traffic_exported",
        request=request,
        target=user.name,
        detail={"format": fmt, "days": days, "rows": len(rows)},
    )
    response = HttpResponse(body, content_type=content_type)
    timestamp = timezone.now().strftime("%Y%m%d-%H%M%S")
    response["Content-Disposition"] = f'attachment; filename="ostium-{user.name}-traffic-{timestamp}.{fmt}"'
    return response


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def user_import(request):
    form = UserImportForm()
    outcome = None
    if request.method == "POST":
        form = UserImportForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                rows = read_user_upload(form.cleaned_data["file"])
                outcome = import_user_rows(
                    rows,
                    dry_run=bool(form.cleaned_data["dry_run"]),
                    update=bool(form.cleaned_data["update_existing"]),
                )
            except (OSError, ValueError, UnicodeDecodeError) as exc:
                form.add_error("file", f"无法读取导入文件：{exc}")
            else:
                if not outcome.dry_run:
                    record_audit(
                        action="user.imported",
                        request=request,
                        detail={
                            "created": outcome.created,
                            "updated": outcome.updated,
                            "skipped": outcome.skipped,
                            "errors": len(outcome.errors),
                            "source": "console",
                        },
                    )
                    messages.success(
                        request,
                        f"导入完成：创建 {outcome.created}，更新 {outcome.updated}，"
                        f"跳过 {outcome.skipped}，错误 {len(outcome.errors)}。",
                    )
    return render(
        request,
        "console/user_import.html",
        {"active_nav": "users", "form": form, "outcome": outcome},
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def user_create(request):
    form = UserEditForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        record_audit(action="user.created", request=request, target=user.name)
        messages.success(request, f"用户 {user.name} 已创建，订阅 token 可在详情页显示。")
        return redirect("console:user_detail", user_id=user.pk)
    return render(
        request,
        "console/user_create.html",
        {"active_nav": "users", "form": form},
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET"])
def subscription_check(request, user_id):
    user = get_object_or_404(ProxyUser, pk=user_id)
    results = check_subscription(user, host=public_host(request))
    return render(
        request,
        "console/subscription_check.html",
        {
            "active_nav": "subscriptions",
            "user": user,
            "results": results,
            "all_ok": all(result.status != "fail" for result in results),
        },
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def user_detail(request, user_id):
    user = get_object_or_404(ProxyUser, pk=user_id)
    revealed = False
    form = UserEditForm(instance=user)

    if request.method == "POST":
        action = request.POST.get("action", "save")
        if action == "save":
            form = UserEditForm(request.POST, instance=user)
            if form.is_valid():
                form.save()
                record_audit(action="user.updated", request=request, target=user.name)
                messages.success(request, "用户设置已保存，核心配置将在数秒内应用。")
                return redirect("console:user_detail", user_id=user.pk)
        elif action == "reveal":
            revealed = True
            record_audit(action="subscription.revealed", request=request, target=user.name)
        elif action == "rotate_subscription":
            user.rotate_subscription_token()
            record_audit(action="subscription.rotated", request=request, target=user.name)
            revealed = True
            messages.success(request, "订阅 token 已轮换，旧链接立即失效。")
            form = UserEditForm(instance=user)
        elif action == "rotate_credentials":
            user.rotate_credentials()
            record_audit(action="user.credentials_rotated", request=request, target=user.name)
            messages.success(request, "凭据已轮换，客户端需要重新导入订阅。")
            form = UserEditForm(instance=user)
        elif action == "reset_usage":
            user.reset_usage()
            record_audit(action="user.usage_reset", request=request, target=user.name)
            messages.success(request, "流量计数已重置。")
            form = UserEditForm(instance=user)
        elif action == "delete":
            name = user.name
            user.delete()
            record_audit(action="user.deleted", request=request, target=name)
            messages.success(request, f"用户 {name} 已删除。")
            return redirect("console:users")
        else:
            return HttpResponseBadRequest("Unknown action.")

    links = subscription_links(user, request) if revealed else []
    endpoints = build_endpoints(user, public_host(request)) if revealed else []
    context = {
        "active_nav": "users",
        "user": user,
        "form": form,
        "revealed": revealed,
        "token": user.reveal_subscription_token() if revealed else masked_token(user),
        "links": links,
        "endpoints": endpoints,
        "qr": qr_data_uri(subscription_url(user, "base64", request)) if revealed else "",
        "userinfo": userinfo_header(user),
        "series": _fill_series(30, user=user),
        "audit_events": AuditEvent.objects.filter(target=user.name)[:20],
        "live": read_usage().get("users", {}).get(user.name, {}),
    }
    return render(request, "console/user_detail.html", context)


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def inbounds(request):
    records = list(Inbound.objects.select_related("certificate").all())
    forms = {record.kind: InboundForm(instance=record, prefix=record.kind) for record in records}
    if request.method == "POST":
        kind = request.POST.get("kind")
        record = next((item for item in records if item.kind == kind), None)
        if record is None:
            raise Http404("Unknown inbound")
        action = request.POST.get("action")
        if action == "rotate_keys":
            record.rotate_keys()
            record_audit(action="inbound.keys_rotated", request=request, target=kind)
            messages.success(request, f"{record.short_label} 密钥已轮换，客户端需要重新导入订阅。")
            return redirect("console:inbounds")
        if action == "randomize_port":
            try:
                record.port = pick_random_port(record)
            except RuntimeError as exc:
                messages.error(request, str(exc))
            else:
                record.save(update_fields=["port", "updated_at"])
                mark_dirty()
                record_audit(action="inbound.port_randomized", request=request, target=kind)
                messages.success(
                    request,
                    f"{record.short_label} 已切换到随机端口 {record.port}；请在云防火墙放行并重新分发订阅。",
                )
            return redirect("console:inbounds")
        if action == "rotate_camouflage":
            if record.kind != Inbound.Kind.VLESS:
                return HttpResponseBadRequest("Only VLESS Reality has a camouflage target.")
            try:
                target = pick_reality_target(record.params.get("server_name"))
            except RuntimeError as exc:
                messages.error(request, str(exc))
            else:
                record.update_params(server_name=target, handshake_server=target, handshake_port=443)
                record.save(update_fields=["params_enc", "updated_at"])
                mark_dirty()
                record_audit(action="inbound.camouflage_rotated", request=request, target=kind)
                messages.success(
                    request,
                    f"Reality 伪装已切换到 {target}；客户端需要重新导入订阅。",
                )
            return redirect("console:inbounds")
        form = InboundForm(request.POST, instance=record, prefix=kind)
        if form.is_valid():
            form.save()
            record_audit(action="inbound.updated", request=request, target=kind)
            messages.success(request, f"{record.short_label} 已保存，配置将在数秒内应用。")
            return redirect("console:inbounds")
        forms[kind] = form

    today = timezone.localdate()
    month_start = today - timedelta(days=29)

    def traffic_map(queryset):
        return {
            row["kind"]: {
                "uplink": row["uplink"] or 0,
                "downlink": row["downlink"] or 0,
                "total": (row["uplink"] or 0) + (row["downlink"] or 0),
            }
            for row in queryset.values("kind").annotate(uplink=Sum("uplink"), downlink=Sum("downlink"))
        }

    today_traffic = traffic_map(InboundTrafficDaily.objects.filter(day=today))
    month_traffic = traffic_map(InboundTrafficDaily.objects.filter(day__gte=month_start))
    for record in records:
        record.traffic_today = today_traffic.get(record.kind, {"uplink": 0, "downlink": 0, "total": 0})
        record.traffic_month = month_traffic.get(record.kind, {"uplink": 0, "downlink": 0, "total": 0})

    return render(
        request,
        "console/inbounds.html",
        {
            "active_nav": "inbounds",
            "records": records,
            "forms": forms,
            "state": RuntimeState.load(),
        },
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET"])
def inbound_health(request):
    return render(
        request,
        "console/inbound_health.html",
        {
            "active_nav": "inbounds",
            "health": check_inbounds(),
        },
    )


@staff_member_required(login_url="accounts:login")
def subscriptions(request):
    queryset = ProxyUser.objects.all().order_by("name")
    query = request.GET.get("q", "").strip()
    if query:
        queryset = queryset.filter(name__icontains=query)
    page = _page(request, queryset, per_page=25)
    for user in page:
        user.token_masked = masked_token(user)
        user.subscription_url = subscription_url(user, "base64", request)
    return render(
        request,
        "console/subscriptions.html",
        {
            "active_nav": "subscriptions",
            "page": page,
            "query": query,
            "enabled_inbounds": Inbound.objects.filter(enabled=True).count(),
            "service_labels": [group.label for group in SERVICE_GROUPS],
            "mirror_count": len(DIRECT_MIRROR_DOMAINS),
        },
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def connections(request):
    client = ClashClient()
    error = ""
    items: list[dict] = []
    if request.method == "POST":
        action = request.POST.get("action")
        try:
            if action == "close_all":
                client.close_all()
                record_audit(action="connections.closed_all", request=request)
                messages.success(request, "已关闭全部连接。")
            elif action == "close" and request.POST.get("connection_id"):
                client.close_connection(request.POST["connection_id"])
                record_audit(action="connection.closed", request=request, target=request.POST["connection_id"])
                messages.success(request, "连接已关闭。")
        except ClashError as exc:
            messages.error(request, f"核心 API 不可用：{exc}")
        return redirect("console:connections")

    query = request.GET.get("q", "").strip().lower()
    try:
        items = client.connections()
        if query:
            items = [
                item
                for item in items
                if query in (item["user"] + item["host"] + item["network"] + item["inbound"]).lower()
            ]
        items = items[:300]
    except ClashError as exc:
        error = str(exc)
    return render(
        request,
        "console/connections.html",
        {"active_nav": "connections", "connections": items, "error": error, "query": query},
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def certificate_import(request):
    form = CertificateImportForm(request.POST or None, request.FILES or None)
    if request.method == "POST" and form.is_valid():
        try:
            certificate = import_certificate(
                domain=form.cleaned_data["domain"],
                cert_pem=form.cleaned_data["certificate"],
                key_pem=form.cleaned_data["private_key"],
                auto_renew=form.cleaned_data["auto_renew"],
                actor=request.user,
            )
        except Exception as exc:
            form.add_error(None, str(exc))
        else:
            record_audit(action="certificate.imported", request=request, target=certificate.domain)
            messages.success(request, f"证书 {certificate.domain} 已导入。")
            return redirect("console:certificates")
    return render(
        request,
        "console/certificate_import.html",
        {"active_nav": "certificates", "form": form},
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def certificates(request):
    if request.method == "POST":
        if request.POST.get("action") == "sync_certbot":
            from ostium.certificates.services import sync_directory

            source = paths.imports_dir() / "letsencrypt"
            try:
                certificates = sync_directory(source)
            except Exception as exc:
                messages.error(request, f"certbot 证书同步失败：{exc}")
            else:
                record_audit(
                    action="certificate.certbot_synced",
                    request=request,
                    target=str(source),
                    detail={"domains": [item.domain for item in certificates]},
                )
                messages.success(request, f"已同步 {len(certificates)} 张 certbot 证书。")
            return redirect("console:certificates")

        certificate = get_object_or_404(Certificate, pk=request.POST.get("certificate_id"))
        from ostium.certificates.services import refresh_status

        refresh_status(certificate)
        record_audit(action="certificate.refreshed", request=request, target=certificate.domain)
        messages.success(request, "证书状态已刷新。")
        return redirect("console:certificates")
    records = list(Certificate.objects.all().prefetch_related("inbounds"))
    return render(
        request,
        "console/certificates.html",
        {
            "active_nav": "certificates",
            "records": records,
            "certificate_status": certificate_status(),
            "import_url": reverse("console:certificate_import"),
        },
    )


_LOG_LEVEL_RE = re.compile(r"\b(FATAL|ERROR|WARN|INFO|DEBUG|TRACE)\b")


@staff_member_required(login_url="accounts:login")
def logs(request):
    source = request.GET.get("source", "sing-box")
    if source not in {"sing-box", "ostium"}:
        raise Http404("Unknown log source")
    path = paths.singbox_log_path() if source == "sing-box" else paths.ostium_log_path()
    content = tail_file(path, max_bytes=2 * 1024 * 1024)
    if request.GET.get("download") == "1":
        response = HttpResponse(content, content_type="text/plain; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="{source}.log"'
        return response
    query = request.GET.get("q", "").strip()
    lines = content.splitlines()
    if query:
        lines = [line for line in lines if query.lower() in line.lower()]
    lines = lines[-2000:]
    rendered = []
    for line in lines:
        match = _LOG_LEVEL_RE.search(line)
        level = match.group(1).lower() if match else ""
        rendered.append({"text": line, "level": level})
    return render(
        request,
        "console/logs.html",
        {
            "active_nav": "logs",
            "source": source,
            "lines": rendered,
            "query": query,
            "bytes": len(content),
            "path": str(path),
        },
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def jobs(request):
    if request.method == "POST" and request.POST.get("action") == "cancel":
        from ostium.operations.services import cancel_queued_job

        task_id = request.POST.get("task_id", "")
        if cancel_queued_job(task_id):
            record_audit(action="job.cancelled", request=request, target=task_id)
            messages.success(request, "任务已从队列移除。")
        else:
            messages.warning(request, "任务已经开始或不在队列中，无法取消。")
        return redirect("console:jobs")
    from django_q.models import OrmQ

    queryset = Task.objects.all().order_by("-started")
    queued = list(OrmQ.objects.all()[:100])
    return render(
        request,
        "console/jobs.html",
        {"active_nav": "jobs", "page": _page(request, queryset, 30), "queued": queued},
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def system(request):
    if request.GET.get("download") == "diagnostics":
        payload = build_diagnostics()
        record_audit(action="diagnostics.exported", request=request)
        response = HttpResponse(payload, content_type="application/gzip")
        timestamp = timezone.now().strftime("%Y%m%d-%H%M%S")
        response["Content-Disposition"] = f'attachment; filename="ostium-diagnostics-{timestamp}.tar.gz"'
        return response

    form = BackupForm()
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "restart_core":
            mark_dirty()
            record_audit(action="engine.restart_requested", request=request)
            messages.success(request, "已请求应用最新配置。")
            return redirect("console:system")
        if action == "backup":
            form = BackupForm(request.POST)
            if form.is_valid():
                try:
                    backup = create_backup(
                        password=form.cleaned_data["password"],
                        note=form.cleaned_data["note"],
                        actor=request.user,
                    )
                except Exception as exc:
                    form.add_error(None, str(exc))
                else:
                    record_audit(action="backup.created", request=request, target=backup.filename)
                    messages.success(request, f"备份已创建：{backup.filename}")
                    return redirect("console:system")

    entrypoint = entrypoint_status()
    checks = run_doctor(entrypoint=entrypoint)
    memory = psutil.virtual_memory()
    disk = shutil.disk_usage(paths.data_dir())
    state = RuntimeState.load()
    return render(
        request,
        "console/system.html",
        {
            "active_nav": "system",
            "checks": checks,
            "summary": doctor_summary(checks),
            "entrypoint": entrypoint,
            "state": state,
            "form": form,
            "backups": Backup.objects.all()[:10],
            "backup_overview": backup_overview(),
            "memory": memory,
            "disk": disk,
            "cpu_percent": psutil.cpu_percent(interval=0.05),
            "loadavg": psutil.getloadavg() if hasattr(psutil, "getloadavg") else (0, 0, 0),
            "uptime": time.time() - psutil.boot_time(),
            "singbox_version": binary_version(),
            "version": __version__,
            "build_commit": BUILD_COMMIT,
            "build_date": BUILD_DATE,
        },
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def backup_detail(request, backup_id):
    backup = get_object_or_404(Backup, pk=backup_id)
    form = BackupVerifyForm()
    verification = None
    verify_error = ""
    if request.method == "POST":
        if request.POST.get("action") != "verify":
            return HttpResponseBadRequest("Unknown action.")
        form = BackupVerifyForm(request.POST)
        if form.is_valid():
            password = (form.cleaned_data.get("password") or "").strip() or get_backup_password()
            if not password:
                form.add_error(None, "请输入备份密码，或先在「设置 → 自动备份密码」配置密码。")
            else:
                try:
                    verification = verify_backup_file(backup_file_path(backup.filename), password=password)
                except BackupError as exc:
                    verify_error = str(exc)
                    record_audit(
                        action="backup.verify_failed",
                        request=request,
                        target=backup.filename,
                        detail={"error": verify_error[:500]},
                    )
                except Exception:
                    verify_error = "备份验证失败，请检查文件是否完整。"
                    record_audit(
                        action="backup.verify_failed",
                        request=request,
                        target=backup.filename,
                        detail={"error": verify_error},
                    )
                else:
                    record_audit(
                        action="backup.verified",
                        request=request,
                        target=backup.filename,
                        detail={
                            "version": verification["version"],
                            "created_at": verification["created_at"],
                            "certs": verification["certs"],
                            "has_runtime_config": verification["has_runtime_config"],
                        },
                    )
                    messages.success(request, "备份验证通过：可以正常解密并读取数据库。")
    return render(
        request,
        "console/backup_detail.html",
        {
            "active_nav": "system",
            "backup": backup,
            "form": form,
            "verification": verification,
            "verify_error": verify_error,
        },
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET"])
def backup_download(request, backup_id):
    backup = get_object_or_404(Backup, pk=backup_id)
    try:
        path = backup_file_path(backup.filename)
    except BackupError as exc:
        raise Http404("Backup file is missing.") from exc
    if not path.is_file():
        raise Http404("Backup file is missing.")
    record_audit(action="backup.downloaded", request=request, target=backup.filename)
    return FileResponse(
        path.open("rb"),
        as_attachment=True,
        filename=backup.filename,
        content_type="application/octet-stream",
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["POST"])
def backup_copy(request, backup_id):
    backup = get_object_or_404(Backup, pk=backup_id)
    try:
        path = backup_file_path(backup.filename)
    except BackupError as exc:
        messages.error(request, f"备份文件不可用：{exc}")
        return redirect("console:backup_detail", backup_id=backup.pk)
    result = run_backup_copy(path, actor=request.user, request=request)
    if not result.configured:
        messages.error(request, "没有配置 OSTIUM_BACKUP_COPY_COMMAND，无法复制到异地。")
    elif result.ok:
        messages.success(request, result.detail)
    else:
        messages.error(request, result.detail)
    return redirect("console:backup_detail", backup_id=backup.pk)


@staff_member_required(login_url="accounts:login")
@require_http_methods(["POST"])
def backup_delete(request, backup_id):
    backup = get_object_or_404(Backup, pk=backup_id)
    filename = backup.filename
    try:
        delete_backup(backup, actor=request.user)
    except (BackupError, OSError) as exc:
        messages.error(request, f"备份文件删除失败：{exc}")
    else:
        messages.success(request, f"备份已删除：{filename}")
    return redirect("console:system")


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def settings_view(request):
    backup_form = BackupPasswordForm()
    backup_source = backup_password_source()
    if request.method == "POST" and request.POST.get("action") == "save_backup_password":
        backup_form = BackupPasswordForm(request.POST)
        if backup_form.is_valid():
            try:
                save_backup_password(backup_form.cleaned_data["password"])
            except Exception as exc:
                backup_form.add_error(None, str(exc))
            else:
                record_audit(action="backup.password_updated", request=request)
                messages.success(request, "自动备份密码已保存到服务器密码文件。")
                return redirect("console:settings")
        form = SettingsForm()
    elif request.method == "POST" and request.POST.get("action") == "test_webhook":
        from constance import config

        from ostium.operations.webhook import WebhookError, test_webhook

        url = (config.webhook_url or "").strip()
        secret = (config.webhook_secret or "").strip()
        if not url or not secret:
            messages.warning(request, "请先保存 Webhook URL 与密钥，再发送测试。")
        else:
            try:
                delivered = test_webhook(url, secret)
            except WebhookError as exc:
                messages.error(request, f"Webhook 配置无效：{exc}")
                delivered = False
            else:
                if delivered:
                    messages.success(request, "测试 Webhook 已发送成功。")
                else:
                    messages.error(request, "测试 Webhook 发送失败，请检查目标服务。")
            record_audit(
                action="webhook.tested",
                request=request,
                detail={"delivered": delivered},
            )
        return redirect(reverse("console:settings") + "#notifications")
    elif request.method == "POST" and request.POST.get("action") == "test_email":
        from ostium.operations.email_alerts import EmailError, send_test_email

        try:
            delivered = send_test_email()
        except EmailError as exc:
            messages.warning(request, str(exc))
        else:
            if delivered:
                messages.success(request, "测试邮件已发送。")
            else:
                messages.error(request, "测试邮件发送失败，请检查 OSTIUM_EMAIL_URL。")
        return redirect(reverse("console:settings") + "#notifications")
    elif request.method == "POST" and request.POST.get("action") == "clear_backup_password":
        if backup_source == "env":
            messages.error(request, "自动备份密码由 OSTIUM_BACKUP_PASSWORD 环境变量管理，页面不能清除。")
        else:
            clear_backup_password()
            record_audit(action="backup.password_cleared", request=request)
            messages.success(request, "页面保存的自动备份密码已清除。")
            return redirect("console:settings")
        form = SettingsForm()
    elif request.method == "POST":
        form = SettingsForm(request.POST)
        if form.is_valid():
            updated = form.save()
            mark_dirty()
            record_audit(action="settings.updated", request=request, detail={"keys": updated})
            messages.success(request, "设置已保存，核心配置将在数秒内应用。")
            return redirect("console:settings")
    else:
        form = SettingsForm()
    backup_source = backup_password_source()
    groups = {
        "General": ["server_name", "public_host", "public_base_url", "subscription_update_interval"],
        "Network": ["server_dns_mode", "server_dns_doh_url", "block_private_egress", "log_level"],
        "Security": ["maintenance_mode"],
        "Notifications": ["webhook_url", "webhook_secret"],
        "Maintenance": [
            "traffic_retention_days",
            "audit_retention_days",
            "auto_backup_enabled",
            "auto_backup_keep",
        ],
    }
    return render(
        request,
        "console/settings.html",
        {
            "active_nav": "settings",
            "form": form,
            "backup_form": backup_form,
            "backup_password_source": backup_source,
            "backup_password_configured": bool(get_backup_password()),
            "groups": groups,
            "state": RuntimeState.load(),
        },
    )


@staff_member_required(login_url="accounts:login")
@require_http_methods(["POST"])
def alert_ack(request, alert_id):
    from ostium.operations.services import acknowledge_alert

    alert = get_object_or_404(Alert, pk=alert_id)
    acknowledge_alert(alert)
    record_audit(action="alert.acknowledged", request=request, target=alert.code)
    messages.success(request, "告警已确认。")
    return redirect("console:dashboard")


@staff_member_required(login_url="accounts:login")
@require_http_methods(["GET", "POST"])
def api_keys(request):
    form = ApiKeyForm()
    created_key = ""
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create":
            form = ApiKeyForm(request.POST)
            if form.is_valid():
                days = form.cleaned_data["expires_days"]
                expiry = timezone.now() + timedelta(days=days) if days else None
                key, plaintext = ApiKey.objects.create_key(
                    name=form.cleaned_data["name"],
                    scope=form.cleaned_data["scope"],
                    expiry_date=expiry,
                    created_by=request.user,
                )
                record_audit(action="api_key.created", request=request, target=key.name)
                created_key = plaintext
                form = ApiKeyForm()
        elif action == "revoke":
            prefix = request.POST.get("prefix", "").strip()
            updated = ApiKey.objects.filter(prefix=prefix).update(revoked=True)
            if updated:
                record_audit(action="api_key.revoked", request=request, target=prefix)
                messages.success(request, "API 密钥已撤销。")
            else:
                messages.warning(request, "没有找到该 API 密钥。")
            return redirect("console:api_keys")
        else:
            return HttpResponseBadRequest("Unknown action.")
    keys = ApiKey.objects.select_related("created_by").order_by("-created")
    return render(
        request,
        "console/api_keys.html",
        {
            "active_nav": "api_keys",
            "form": form,
            "keys": keys,
            "created_key": created_key,
            "now": timezone.now(),
        },
    )


@staff_member_required(login_url="accounts:login")
def audit(request):
    queryset = AuditEvent.objects.select_related("actor")
    action_filter = request.GET.get("action", "").strip()
    actor = request.GET.get("actor", "").strip()
    target = request.GET.get("target", "").strip()
    if action_filter:
        queryset = queryset.filter(action__startswith=action_filter)
    if actor:
        queryset = queryset.filter(actor__username__icontains=actor)
    if target:
        queryset = queryset.filter(target__icontains=target)
    download = request.GET.get("download", "")
    if download in {"csv", "json"}:
        events = list(queryset[:50000])
        body, content_type = render_audit_export(events, download)
        record_audit(
            action="audit.exported",
            request=request,
            detail={"format": download, "count": len(events)},
        )
        response = HttpResponse(body, content_type=content_type)
        timestamp = timezone.now().strftime("%Y%m%d-%H%M%S")
        response["Content-Disposition"] = f'attachment; filename="ostium-audit-{timestamp}.{download}"'
        return response
    return render(
        request,
        "console/audit.html",
        {
            "active_nav": "audit",
            "page": _page(request, queryset, 50),
            "action_filter": action_filter,
            "actor": actor,
            "target": target,
            "actions": AuditEvent.objects.values_list("action", flat=True).distinct().order_by("action")[:50],
        },
    )
