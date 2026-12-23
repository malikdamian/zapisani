import re
import secrets

from core.models import Perm

LINK = re.compile(r"(?P<url>\S+/set-password\?uid=(?P<uid>[^&\s]+)&token=(?P<token>\S+))")


def set_password_link(mail) -> dict[str, str]:
    """Return url, uid and token of the set-password link in an e-mail."""
    match = LINK.search(mail.body)
    assert match, f"no set-password link in:\n{mail.body}"
    return match.groupdict()


def random_password() -> str:
    """A password made at test run time, so no password-like literals live in the code."""
    return f"Test-{secrets.token_urlsafe(12)}"


DEFAULT_PASSWORD = random_password()

# What the owner switches on for a staff member who books and checks out her own visits.
BOOKING_STAFF = [
    Perm.EDIT_OWN_SCHEDULE,
    Perm.VIEW_OWN_EARNINGS,
    Perm.MANAGE_OWN_BOOKINGS,
    Perm.CLOSE_VISITS,
]
