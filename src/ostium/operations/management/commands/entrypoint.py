"""Check the public console/subscription entrypoint."""

from __future__ import annotations

import json

from django.core.management.base import BaseCommand, CommandError

from ostium.operations.entrypoint import entrypoint_status


class Command(BaseCommand):
    help = "Check Caddy TLS and the public console URL without changing state."

    def add_arguments(self, parser):
        parser.add_argument("action", nargs="?", default="check", choices=["check"])
        parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")

    def handle(self, *args, **options):
        status = entrypoint_status(force=True)
        if options["json"]:
            self.stdout.write(json.dumps(status, ensure_ascii=False, indent=2))
        elif not status["configured"]:
            self.stdout.write(status["detail"])
        else:
            local = status["local"] or {}
            public = status["public"] or {}
            self.stdout.write(f"Public URL: {status['base_url']}")
            self.stdout.write(f"Caddy TLS:  {'PASS' if local.get('ok') else 'FAIL'} - {local.get('detail', '')}")
            self.stdout.write(f"Public HTTPS: {'PASS' if public.get('ok') else 'FAIL'} - {public.get('detail', '')}")
            if local.get("cert_days") is not None:
                self.stdout.write(f"Certificate: {local['cert_days']} days remaining.")
        if not status["ok"]:
            raise CommandError("Entrypoint check failed; see the messages above.")
