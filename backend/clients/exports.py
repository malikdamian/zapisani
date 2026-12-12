"""The client list as a CSV file for Polish Excel (same format as the finance exports)."""

from django.db.models import QuerySet
from django.http import HttpResponse
from django.utils.translation import gettext as _
from django.utils.translation import pgettext

from finance.exports import Cell, Column, Table, file_response, header, table_csv

from .models import Client, ConsentChannel, ConsentPurpose


def birthday(client: Client) -> str:
    if client.birth_day is None or client.birth_month is None:
        return ""
    day = f"{client.birth_day:02d}.{client.birth_month:02d}"
    return f"{day}.{client.birth_year}" if client.birth_year else day


def client_csv(clients: QuerySet[Client]) -> HttpResponse:
    yes, no = _("yes"), _("no")
    consent_columns = [
        Column(f"{_('Consent')}: {ConsentChannel(channel).label} {ConsentPurpose(purpose).label}")
        for channel in ConsentChannel
        for purpose in ConsentPurpose
    ]
    columns = [
        Column(header(Client, "first_name")),
        Column(header(Client, "last_name")),
        Column(header(Client, "phone")),
        Column(header(Client, "email")),
        Column(header(Client, "tags")),
        Column(_("Birthday")),
        Column(header(Client, "city")),
        *consent_columns,
        Column(header(Client, "is_archived")),
    ]
    rows: list[list[Cell]] = [
        [
            client.first_name,
            client.last_name,
            client.phone,
            client.email,
            ", ".join(tag.name for tag in client.tags.all()),
            birthday(client),
            client.city,
            *[yes if consent.granted else no for consent in client.current_consents],
            yes if client.is_archived else no,
        ]
        for client in clients
    ]
    table = Table(_("Clients"), pgettext("file name", "clients"), columns, rows, totals=[])
    return file_response(table_csv(table), name=table.file_name, file_type="csv")
