"""E-mails with links to the frontend. Texts live in core/templates/emails/ (Polish)."""

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.template.loader import render_to_string
from django.utils.encoding import force_bytes
from django.utils.http import urlencode, urlsafe_base64_encode

from .models import Membership, User
from .tasks import send_email
from .tokens import invitation_token_generator, password_reset_token_generator


def set_password_link(user: User, generator: PasswordResetTokenGenerator) -> str:
    query = urlencode(
        {"uid": urlsafe_base64_encode(force_bytes(user.pk)), "token": generator.make_token(user)}
    )
    return f"{settings.FRONTEND_URL}/set-password?{query}"


def send_template(template: str, to: str, context: dict[str, object]) -> None:
    context = {"app_name": settings.APP_NAME, **context}
    subject = render_to_string(f"emails/{template}_subject.txt", context).strip()
    body = render_to_string(f"emails/{template}.txt", context)
    send_email.delay(subject, body, to)


def send_password_reset(user: User) -> None:
    send_template(
        "password_reset",
        user.email,
        {"user": user, "link": set_password_link(user, password_reset_token_generator)},
    )


def send_invitation(membership: Membership, inviter: User | None = None) -> None:
    """New person: link to set a password. Person with a password already: link to log in."""
    user = membership.user
    context = {
        "user": user,
        "tenant_name": membership.tenant.name,
        "inviter_name": inviter and (inviter.get_full_name() or inviter.email),
    }
    if user.has_usable_password():
        send_template(
            "added_to_business", user.email, {**context, "link": f"{settings.FRONTEND_URL}/login"}
        )
    else:
        link = set_password_link(user, invitation_token_generator)
        send_template("invitation", user.email, {**context, "link": link})
