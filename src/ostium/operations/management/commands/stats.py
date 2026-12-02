"""Traffic summary for operators and automation."""

from __future__ import annotations

import json
from datetime import timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Sum
from django.utils import timezone

from ostium.proxy.models import Inbound, InboundTrafficDaily, ProxyUser, TrafficDaily


class Command(BaseCommand):
    help = "Show user and inbound traffic totals."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=7)
        parser.add_argument("--json", action="store_true")

    def handle(self, *args, **options):
        days = options["days"]
        if not 1 <= days <= 365:
            raise CommandError("--days must be between 1 and 365.")
        start = timezone.localdate() - timedelta(days=days - 1)
        user_totals = TrafficDaily.objects.filter(day__gte=start).aggregate(
            uplink=Sum("uplink"), downlink=Sum("downlink")
        )
        inbound_totals = (
            InboundTrafficDaily.objects.filter(day__gte=start)
            .values("kind")
            .annotate(uplink=Sum("uplink"), downlink=Sum("downlink"))
            .order_by("kind")
        )
        inbound_labels = dict(Inbound.Kind.choices)
        by_inbound = [
            {
                "kind": row["kind"],
                "label": inbound_labels.get(row["kind"], row["kind"]),
                "uplink": row["uplink"] or 0,
                "downlink": row["downlink"] or 0,
                "total": (row["uplink"] or 0) + (row["downlink"] or 0),
            }
            for row in inbound_totals
        ]
        top_users = list(
            TrafficDaily.objects.filter(day__gte=start)
            .values("user__name")
            .annotate(uplink=Sum("uplink"), downlink=Sum("downlink"))
        )
        top_users.sort(
            key=lambda row: (row["uplink"] or 0) + (row["downlink"] or 0),
            reverse=True,
        )
        top_users = top_users[:5]
        payload = {
            "days": days,
            "start": start.isoformat(),
            "users": {
                "total": ProxyUser.objects.count(),
                "active": ProxyUser.objects.filter(enabled=True).count(),
                "online": ProxyUser.objects.filter(last_seen_at__gte=timezone.now() - timedelta(seconds=60)).count(),
            },
            "traffic": {
                "uplink": user_totals["uplink"] or 0,
                "downlink": user_totals["downlink"] or 0,
                "total": (user_totals["uplink"] or 0) + (user_totals["downlink"] or 0),
            },
            "by_inbound": by_inbound,
            "top_users": top_users,
        }
        if options["json"]:
            self.stdout.write(json.dumps(payload, ensure_ascii=False, indent=2))
            return
        self.stdout.write(f"Period: last {days} days")
        self.stdout.write(
            f"Users: {payload['users']['total']} total, "
            f"{payload['users']['active']} active, {payload['users']['online']} online"
        )
        traffic = payload["traffic"]
        self.stdout.write(f"Traffic: up {traffic['uplink']} / down {traffic['downlink']} bytes")
        for row in by_inbound:
            self.stdout.write(f"  {row['label']:14} {row['total']:>14} bytes")
        if top_users:
            self.stdout.write("Top users:")
            for row in top_users:
                self.stdout.write(f"  {row['user__name']:24} {row['uplink']:>12} / {row['downlink']:>12} bytes")
