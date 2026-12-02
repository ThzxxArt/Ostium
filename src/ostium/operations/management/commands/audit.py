"""Audit event export."""

from __future__ import annotations

from datetime import datetime, time
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime

from ostium.operations.audit_export import render_audit_export
from ostium.operations.models import AuditEvent
from ostium.operations.services import record_audit


class Command(BaseCommand):
    help = "Export audit events as CSV or JSON."

    def add_arguments(self, parser):
        sub = parser.add_subparsers(dest="subcommand", required=True)
        export = sub.add_parser("export", help="Export filtered audit events.")
        export.add_argument("--format", choices=("csv", "json"), default="csv")
        export.add_argument("--output", default="", help="Write to a file instead of stdout.")
        export.add_argument("--action", default="")
        export.add_argument("--actor", default="")
        export.add_argument("--target", default="")
        export.add_argument("--since", default="", help="ISO timestamp or date (inclusive).")
        export.add_argument("--limit", type=int, default=50000)

    def handle(self, *args, **options):
        if options["subcommand"] != "export":
            raise CommandError("Unknown audit subcommand.")
        self._export(options)

    def _export(self, options):
        if not 1 <= options["limit"] <= 100000:
            raise CommandError("--limit must be between 1 and 100000.")
        queryset = AuditEvent.objects.select_related("actor").order_by("-created_at")
        if options["action"]:
            queryset = queryset.filter(action__startswith=options["action"])
        if options["actor"]:
            queryset = queryset.filter(actor__username__icontains=options["actor"])
        if options["target"]:
            queryset = queryset.filter(target__icontains=options["target"])
        if options["since"]:
            since = parse_datetime(options["since"])
            if since is None:
                date = parse_date(options["since"])
                if date is not None:
                    since = timezone.make_aware(
                        datetime.combine(date, time.min),
                        timezone.get_current_timezone(),
                    )
            if since is None:
                raise CommandError("--since must be an ISO timestamp or date.")
            if timezone.is_naive(since):
                since = timezone.make_aware(since, timezone.get_current_timezone())
            queryset = queryset.filter(created_at__gte=since)

        events = list(queryset[: options["limit"]])
        body, _content_type = render_audit_export(events, options["format"])
        if options["output"]:
            target = Path(options["output"])
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
            self.stdout.write(self.style.SUCCESS(f"Exported {len(events)} audit event(s) to {target}."))
        else:
            self.stdout.write(body, ending="")
        record_audit(
            action="audit.exported",
            detail={"format": options["format"], "count": len(events), "source": "cli"},
        )
