"""Upgrade preflight: run doctor and fail on blocking issues."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from ostium.operations.doctor import run_doctor


class Command(BaseCommand):
    help = "Check whether the instance is ready for an upgrade or maintenance window."

    def add_arguments(self, parser):
        parser.add_argument("--json", action="store_true")
        parser.add_argument("--strict", action="store_true", help="Treat warnings as failures.")

    def handle(self, *args, **options):
        checks = run_doctor()
        passed = sum(1 for check in checks if check["status"] == "pass")
        warned = sum(1 for check in checks if check["status"] == "warn")
        failed = sum(1 for check in checks if check["status"] == "fail")
        payload = {
            "status": "failed" if failed or (options["strict"] and warned) else "ok",
            "pass": passed,
            "warn": warned,
            "fail": failed,
            "checks": checks,
        }
        if options["json"]:
            self.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            for check in checks:
                self.stdout.write(f"[{check['status'].upper()}] {check['name']}: {check['detail']}")
            self.stdout.write(f"Summary: {passed} pass, {warned} warn, {failed} fail.")
        if failed:
            raise CommandError("Preflight failed; fix the FAIL checks before upgrading.")
        if options["strict"] and warned:
            raise CommandError("Preflight has warnings and --strict is enabled.")
