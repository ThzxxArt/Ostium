"""Browser screenshots and accessibility checks.

Run with ``OSTIUM_UI=1 uv run pytest tests/ui`` after installing Chromium.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from django.contrib.auth import get_user_model

pytest.importorskip("playwright")
pytest.importorskip("axe_playwright_python")

if os.environ.get("OSTIUM_UI") != "1":
    pytest.skip("set OSTIUM_UI=1 and install Chromium to run UI tests", allow_module_level=True)

pytestmark = pytest.mark.ui

SCREENSHOTS = Path(__file__).parent / "screenshots"


@pytest.fixture(scope="module", autouse=True)
def require_ui():
    if os.environ.get("OSTIUM_UI") != "1":
        pytest.skip("set OSTIUM_UI=1 and install Chromium to run UI tests")
    SCREENSHOTS.mkdir(parents=True, exist_ok=True)


@pytest.fixture
def browser_user(db):
    from ostium.proxy.models import Inbound
    from ostium.proxy.services import create_proxy_user, initialize_inbounds

    User = get_user_model()
    user = User.objects.create_superuser("admin", "admin@example.com", "Ostium-UI-Password-2026")
    user.ostium_profile.must_change_password = False
    user.ostium_profile.save(update_fields=["must_change_password"])
    initialize_inbounds(enable=("vless", "shadowsocks"))
    alice, _token = create_proxy_user("alice", quota_bytes=100 * 1024**3, quota_cycle="monthly")
    bob, _token = create_proxy_user("bob", quota_bytes=20 * 1024**3)
    assert Inbound.objects.filter(enabled=True).count() == 2

    from datetime import date, timedelta

    from django.utils import timezone

    from ostium.engine.runtime import write_usage
    from ostium.operations.models import RuntimeState
    from ostium.proxy.models import TrafficDaily

    now = timezone.now()
    RuntimeState.objects.filter(pk=1).update(
        desired_revision=12,
        applied_revision=12,
        singbox_running=True,
        singbox_pid=4242,
        singbox_started_at=now - timedelta(days=2, hours=4),
        worker_heartbeat=now,
        config_sha256="a" * 64,
    )
    for offset in range(30):
        TrafficDaily.objects.create(
            user=alice,
            day=date.today() - timedelta(days=offset),
            uplink=(offset % 5 + 1) * 1024**2,
            downlink=(offset % 7 + 2) * 3 * 1024**2,
        )
    TrafficDaily.objects.create(user=bob, day=date.today(), uplink=1024**2, downlink=2 * 1024**2)
    alice.last_seen_at = now
    alice.save(update_fields=["last_seen_at"])
    bob.last_seen_at = now
    bob.save(update_fields=["last_seen_at"])
    write_usage(
        {
            "stats_ok": True,
            "users": {
                "alice": {
                    "uplink_rate": 184320,
                    "downlink_rate": 963379,
                    "online": True,
                    "last_activity": now.isoformat(),
                },
                "bob": {
                    "uplink_rate": 20480,
                    "downlink_rate": 61440,
                    "online": True,
                    "last_activity": now.isoformat(),
                },
            },
        }
    )
    return user


def login(page, live_server):
    page.goto(f"{live_server.url}/accounts/login/")
    page.fill("#id_username", "admin")
    page.fill("#id_password", "Ostium-UI-Password-2026")
    page.click("button[type=submit]")
    page.wait_for_url(f"{live_server.url}/")


def _axe(page):
    from axe_playwright_python.sync_playwright import Axe

    return Axe().run(page)


@pytest.mark.django_db(transaction=True)
def test_screenshots_and_axe(page, live_server, browser_user):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    login(page, live_server)

    viewports = [(1440, 900), (1024, 768), (390, 844)]
    pages = ["/", "/users/", "/subscriptions/", "/system/"]
    for width, height in viewports:
        page.set_viewport_size({"width": width, "height": height})
        for route in pages:
            page.goto(f"{live_server.url}{route}")
            page.emulate_media(color_scheme="dark")
            page.evaluate("document.documentElement.dataset.theme = 'dark'")
            page.wait_for_timeout(250)
            name = route.strip("/").replace("/", "-") or "dashboard"
            full_page = width >= 768
            page.screenshot(path=str(SCREENSHOTS / f"{name}-{width}-dark.png"), full_page=full_page)
            page.emulate_media(color_scheme="light")
            page.evaluate("document.documentElement.dataset.theme = 'light'")
            page.wait_for_timeout(250)
            page.screenshot(path=str(SCREENSHOTS / f"{name}-{width}-light.png"), full_page=full_page)

    page.set_viewport_size({"width": 1440, "height": 900})
    page.goto(f"{live_server.url}/")
    page.evaluate("document.documentElement.dataset.theme = 'dark'")
    assert page.evaluate("typeof window.Chart") == "function"
    assert not errors, errors
    assert page.evaluate("Boolean(window.__ostiumChart)") is True
    results = _axe(page)
    critical = [violation for violation in results.response["violations"] if violation.get("impact") == "critical"]
    assert not critical, critical


@pytest.mark.django_db(transaction=True)
def test_all_console_pages_no_overflow_and_axe(page, live_server, browser_user):
    from ostium.operations.models import Backup
    from ostium.proxy.models import ProxyUser

    alice = ProxyUser.objects.get(name="alice")
    backup = Backup.objects.create(filename="ui-backup.ostb", size=1024, note="ui")
    routes = [
        ("dashboard", "/"),
        ("users", "/users/"),
        ("user-create", "/users/new/"),
        ("user-import", "/users/import/"),
        ("user-detail", f"/users/{alice.pk}/"),
        ("subscription-check", f"/users/{alice.pk}/subscription-check/"),
        ("subscriptions", "/subscriptions/"),
        ("inbounds", "/inbounds/"),
        ("inbound-health", "/inbounds/health/"),
        ("connections", "/connections/"),
        ("certificates", "/certificates/"),
        ("logs", "/logs/"),
        ("jobs", "/jobs/"),
        ("settings", "/settings/"),
        ("audit", "/audit/"),
        ("api-keys", "/api-keys/"),
        ("backup-detail", f"/system/backups/{backup.pk}/"),
    ]
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    login(page, live_server)
    for width, height in ((1440, 900), (390, 844)):
        page.set_viewport_size({"width": width, "height": height})
        for name, route in routes:
            page.goto(f"{live_server.url}{route}")
            page.wait_for_timeout(120)
            assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"), (
                width,
                route,
            )
            assert page.locator('a[href^="/admin/"]').count() == 0, route
            assert "Django Admin" not in page.locator("body").inner_text(), route
            page.screenshot(
                path=str(SCREENSHOTS / f"page-{name}-{width}.png"),
                full_page=width >= 768,
            )
    page.set_viewport_size({"width": 1440, "height": 900})
    for _name, route in routes:
        page.goto(f"{live_server.url}{route}")
        results = _axe(page)
        serious = [
            violation
            for violation in results.response["violations"]
            if violation.get("impact") in {"critical", "serious"}
        ]
        assert not serious, (route, serious)
    assert not errors, errors


@pytest.mark.django_db(transaction=True)
def test_subscription_links_wrap_and_copy(page, live_server, browser_user):
    from ostium.proxy.models import ProxyUser

    alice = ProxyUser.objects.get(name="alice")
    detail_url = f"{live_server.url}/users/{alice.pk}/"
    page.set_viewport_size({"width": 1440, "height": 900})
    login(page, live_server)
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])

    def reveal_links(width, height):
        page.set_viewport_size({"width": width, "height": height})
        page.goto(detail_url)
        page.click("button:has-text('显示完整链接')")
        page.wait_for_timeout(400)
        fields = page.locator(".copy-field--wrap")
        assert fields.count() >= 3
        for index in range(fields.count()):
            field = fields.nth(index)
            assert field.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            assert field.locator("code").evaluate("el => el.scrollWidth <= el.clientWidth + 1")
            assert field.locator("code").evaluate("el => el.scrollHeight <= el.clientHeight + 1")
            assert field.locator("[data-copy]").is_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")
        return fields

    fields = reveal_links(1440, 900)
    first = fields.first
    assert first.locator("code").inner_text().startswith("http")
    expected = first.locator("[data-copy]").get_attribute("data-copy")
    first.locator("[data-copy]").click()
    page.wait_for_selector(".toast")
    assert "已复制" in page.locator(".toast").first.inner_text()
    assert page.evaluate("navigator.clipboard.readText()") == expected
    page.screenshot(path=str(SCREENSHOTS / "audit-subscription-links-1440.png"), full_page=True)

    reveal_links(390, 844)
    page.screenshot(path=str(SCREENSHOTS / "audit-subscription-links-390.png"), full_page=True)


@pytest.mark.django_db(transaction=True)
def test_mobile_navigation_and_focus(page, live_server, browser_user):
    page.set_viewport_size({"width": 390, "height": 844})
    login(page, live_server)
    assert page.evaluate("document.querySelector('.sidebar').inert") is True
    page.click(".mobile-menu-btn")
    assert page.locator(".sidebar.sidebar--open").is_visible()
    assert page.evaluate("document.querySelector('.sidebar').inert") is False
    page.evaluate("document.querySelector(\".sidebar .nav-item[href='/users/']\").click()")
    page.wait_for_url(f"{live_server.url}/users/")

    page.click("#command-open")
    page.wait_for_selector("#command-palette:not(.hidden)")
    for _ in range(12):
        page.keyboard.press("Tab")
    assert page.evaluate("document.getElementById('command-palette').contains(document.activeElement)") is True


@pytest.mark.django_db(transaction=True)
def test_shell_rail_and_mobile_boundary(page, live_server, browser_user):
    page.set_viewport_size({"width": 1440, "height": 900})
    login(page, live_server)
    page.goto(f"{live_server.url}/")
    rail = page.evaluate(
        """() => {
            const shell = document.querySelector('.app-shell');
            const sidebar = document.querySelector('.sidebar');
            const before = getComputedStyle(shell, '::before');
            return {
                display: before.display,
                width: parseFloat(before.width),
                height: parseFloat(before.height),
                sidebarWidth: parseFloat(getComputedStyle(sidebar).width),
                shellHeight: shell.getBoundingClientRect().height,
            };
        }"""
    )
    assert rail["display"] != "none"
    assert abs(rail["width"] - rail["sidebarWidth"]) <= 1
    assert rail["height"] >= rail["shellHeight"] - 1

    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{live_server.url}/")
    nav = page.locator(".mobile-nav").bounding_box()
    assert nav is not None
    assert abs((nav["y"] + nav["height"]) - 844) <= 1
    metrics = page.evaluate(
        """() => {
            const nav = document.querySelector('.mobile-nav').getBoundingClientRect();
            const content = document.querySelector('.content');
            return {
                navHeight: nav.height,
                paddingBottom: parseFloat(getComputedStyle(content).paddingBottom),
            };
        }"""
    )
    assert metrics["paddingBottom"] >= metrics["navHeight"] - 1

    page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
    page.wait_for_timeout(100)
    overlap = page.evaluate(
        """() => {
            const nav = document.querySelector('.mobile-nav').getBoundingClientRect();
            const content = document.querySelector('.content');
            return {
                lastBottom: content.lastElementChild.getBoundingClientRect().bottom,
                navTop: nav.top,
            };
        }"""
    )
    assert overlap["lastBottom"] <= overlap["navTop"] + 1


@pytest.mark.django_db(transaction=True)
def test_long_username_does_not_overflow(page, live_server, browser_user):
    from ostium.proxy.services import create_proxy_user

    long_user, _ = create_proxy_user("x" * 64)
    page.set_viewport_size({"width": 390, "height": 844})
    login(page, live_server)
    page.goto(f"{live_server.url}/users/{long_user.pk}/")
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1")


@pytest.mark.django_db(transaction=True)
def test_users_bulk_select_all_and_disable(page, live_server, browser_user):
    from ostium.proxy.models import ProxyUser

    page.set_viewport_size({"width": 1440, "height": 900})
    login(page, live_server)
    page.goto(f"{live_server.url}/users/")
    page.locator('[data-select-all="user_ids"]').check()
    assert page.locator('input[name="user_ids"]:checked').count() == 2
    page.select_option("#bulk-action", "disable")
    page.once("dialog", lambda dialog: dialog.accept())
    page.click("button:has-text('应用到选中')")
    page.wait_for_selector(".toast")
    assert "已对 2 个用户执行" in page.locator(".toast").first.inner_text()
    assert not ProxyUser.objects.filter(enabled=True).exists()


@pytest.mark.django_db(transaction=True)
def test_admin_pages_work_under_csp(page, live_server, browser_user):
    from ostium.proxy.models import ProxyUser

    proxy_user = ProxyUser.objects.get(name="alice")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    login(page, live_server)
    page.goto(f"{live_server.url}/admin/proxy/proxyuser/")
    page.wait_for_timeout(300)
    assert page.locator("#result_list tbody tr").first.is_visible()
    page.goto(f"{live_server.url}/admin/proxy/proxyuser/{proxy_user.pk}/change/")
    page.wait_for_timeout(200)
    page.goto(f"{live_server.url}/admin/proxy/proxyuser/{proxy_user.pk}/subscription/")
    page.wait_for_timeout(300)
    dialogs = []
    page.once("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
    page.locator("form[data-confirm] button[type=submit]").click()
    page.wait_for_timeout(200)
    assert dialogs, "rotate confirmation did not appear"
    assert not [error for error in errors if "Content Security Policy" in error], errors
