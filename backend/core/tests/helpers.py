import re

LINK = re.compile(r"(?P<url>\S+/set-password\?uid=(?P<uid>[^&\s]+)&token=(?P<token>\S+))")


def set_password_link(mail) -> dict:
    """Return url, uid and token of the set-password link in an e-mail."""
    match = LINK.search(mail.body)
    assert match, f"no set-password link in:\n{mail.body}"
    return match.groupdict()
