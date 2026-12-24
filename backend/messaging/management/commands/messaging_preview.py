from argparse import ArgumentParser
from typing import Any

from django.core.management.base import BaseCommand, CommandError

from bookings.models import Booking
from messaging.models import VISIT_TEMPLATE_KINDS, Channel
from messaging.providers import ConsoleSmsProvider, Sms
from messaging.recipients import Skip, recipient_for
from messaging.rendering import email_body, render, visit_values
from messaging.sms_text import count_sms, sms_text
from messaging.templates import messaging_settings, template_for


class Command(BaseCommand):
    help = (
        "Prints the message a template makes for a visit, as the console provider would send "
        "it. Nothing is sent and nothing is logged."
    )

    def add_arguments(self, parser: ArgumentParser) -> None:
        parser.add_argument("booking_id", type=int)
        parser.add_argument(
            "--kind", default="reminder", choices=[kind.value for kind in VISIT_TEMPLATE_KINDS]
        )
        parser.add_argument("--channel", default=Channel.SMS, choices=Channel.values)

    def handle(self, *args: Any, **options: Any) -> None:
        booking = (
            Booking.objects.select_related("tenant", "client")
            .filter(pk=options["booking_id"])
            .first()
        )
        if booking is None:
            raise CommandError(f"Visit {options['booking_id']} does not exist.")
        settings = messaging_settings(booking.tenant)
        template = template_for(booking.tenant, options["kind"], options["channel"])
        values = visit_values(booking, settings)

        recipient = recipient_for(booking.client, options["channel"])
        if isinstance(recipient, Skip):
            self.stdout.write(self.style.WARNING(f"Would be skipped: {recipient.reason}"))
            address = booking.client.phone or booking.client.email or "?"
        else:
            address = recipient.address

        if options["channel"] == Channel.EMAIL:
            self.stdout.write(
                f"--- E-mail to {address}\nSubject: {render(template.subject, values)}"
            )
            self.stdout.write(f"{email_body(template.text, values)}\n---")
            return
        text = sms_text(render(template.text, values), settings.strip_diacritics)
        count = count_sms(text)
        ConsoleSmsProvider(self.stdout).send(Sms(to=address, text=text, sender=settings.sms_sender))
        if count.unicode_characters:
            self.stdout.write(
                self.style.WARNING(
                    "Characters outside GSM-7 (70 per part): " + " ".join(count.unicode_characters)
                )
            )
        self.stdout.write(f"Cost: {count.parts} x {settings.sms_part_price} PLN")
