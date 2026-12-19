"""Service connectivity checks."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand

from ostium.operations.service_probe import probe_payload, probe_services


class Command(BaseCommand):
    help = "Probe connectivity to GitHub, Google, Hugging Face, YouTube, NPM, PyPI and Docker Hub."

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest="subcommand", required=True)
        check = sub.add_parser("check", help="Run HTTPS connectivity probes.")
        check.add_argument("--json", action="store_true")
        check.add_argument("--timeout", type=float, default=5.0, help="Per-service timeout in seconds (1-30).")

    def handle(self, *args, **options):
        if options["subcommand"] != "check":  # pragma: no cover - parser enforces subcommands
            raise SystemExit(1)
        results = probe_services(timeout=options["timeout"])
        if options["json"]:
            self.stdout.write(json.dumps(probe_payload(results), indent=2, ensure_ascii=False))
        else:
            for item in results:
                marker = "PASS" if item.ok else "FAIL"
                latency = f"{item.latency_ms}ms" if item.latency_ms is not None else "-"
                self.stdout.write(f"[{marker}] {item.label:12} {item.detail:24} {latency:>7}  {item.url}")
            passed = sum(1 for item in results if item.ok)
            self.stdout.write(f"\n{passed}/{len(results)} services reachable")
        if not all(item.ok for item in results):
            raise SystemExit(1)
