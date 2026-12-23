import datetime as dt
import json
from typing import Any

from django.core.management.base import BaseCommand, CommandError, CommandParser

from clients.models import Client, ClientRemoval
from clients.removal import remove_client_data


class Command(BaseCommand):
    help = (
        "The log of removed client data (docs/client-data-removal.md). "
        "'export' prints it as JSON lines, without personal data; 'repeat FILE' removes the same "
        "clients again after a backup from before their removal was restored."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        actions = parser.add_subparsers(dest="action", required=True)
        actions.add_parser("export")
        actions.add_parser("repeat").add_argument("file")

    def handle(self, *args: Any, **options: Any) -> None:
        if options["action"] == "export":
            self._export()
        else:
            self._repeat(options["file"])

    def _export(self) -> None:
        for removal in ClientRemoval.objects.order_by("removed_at", "pk"):
            line = {
                "tenant": removal.tenant_id,
                "client": removal.client_id,
                "requested_on": removal.requested_on.isoformat(),
                "removed_at": removal.removed_at.isoformat(),
            }
            self.stdout.write(json.dumps(line))

    def _repeat(self, path: str) -> None:
        try:
            with open(path, encoding="utf-8") as file:
                entries = [json.loads(line) for line in file if line.strip()]
            removals = [
                (
                    int(entry["tenant"]),
                    int(entry["client"]),
                    dt.date.fromisoformat(entry["requested_on"]),
                    dt.datetime.fromisoformat(entry["removed_at"]),
                )
                for entry in entries
            ]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise CommandError(f"Cannot read {path}: {error}") from error

        done = 0
        for tenant, pk, requested_on, removed_at in removals:
            client = Client.objects.filter(tenant=tenant, pk=pk).first()
            if client is None:
                self.stderr.write(f"Client {pk} is not in this database.")
            # A merged record is removed together with the one that stayed.
            elif client.data_removed_at is None and client.merged_into_id is None:
                remove_client_data(
                    client,
                    requested_on=requested_on,
                    removed_at=removed_at,
                    user=None,
                    repeated=True,
                )
                done += 1
        left = Client.objects.filter(
            pk__in=[pk for _tenant, pk, _day, _moment in removals], data_removed_at=None
        )
        if left:
            raise CommandError(f"Not removed: {', '.join(str(client.pk) for client in left)}")
        self.stdout.write(f"Removed again: {done} of {len(removals)}.")
