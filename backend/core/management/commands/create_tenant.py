from typing import Any

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError, CommandParser
from django.core.validators import validate_email
from django.db import transaction
from django.utils.text import slugify

from core import emails
from core.models import Membership, Role, Tenant, User
from core.tokens import invitation_token_generator


class Command(BaseCommand):
    help = (
        "Create a business (tenant) and its owner. A new owner gets an e-mail with a link "
        "to set a password; the link is also printed here."
    )

    def add_arguments(self, parser: CommandParser) -> None:
        parser.add_argument("name", help='Business name, e.g. "Salon Ola".')
        parser.add_argument("owner_email")
        parser.add_argument("--slug", help="Defaults to the name in slug form.")
        parser.add_argument("--first-name", default="", help="Owner's first name.")
        parser.add_argument("--last-name", default="", help="Owner's last name.")

    def handle(self, *args: Any, **options: Any) -> None:
        name: str = options["name"]
        email = User.objects.normalize_email(options["owner_email"])
        tenant = Tenant(name=name, slug=options["slug"] or slugify(name))
        try:
            validate_email(email)
            tenant.full_clean()
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error

        with transaction.atomic():
            tenant.save()
            user = User.objects.filter(email=email).first()
            if user is None:
                user = User.objects.create_user(
                    email=email, first_name=options["first_name"], last_name=options["last_name"]
                )
            membership = Membership.objects.create(tenant=tenant, user=user, role=Role.OWNER)

        emails.send_invitation(membership)
        self.stdout.write(
            self.style.SUCCESS(f"Created {tenant.name} ({tenant.slug}) with owner {user.email}.")
        )
        if user.has_usable_password():
            self.stdout.write("The owner already has an account and can log in.")
        else:
            link = emails.set_password_link(user, invitation_token_generator)
            self.stdout.write(f"Set-password link (valid for 7 days): {link}")
