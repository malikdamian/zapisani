"""Tokens for links sent by e-mail."""

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator, default_token_generator
from django.utils.crypto import constant_time_compare
from django.utils.http import base36_to_int

from .models import User


class InvitationTokenGenerator(PasswordResetTokenGenerator):
    """Like the password reset token, but valid for ``INVITATION_TIMEOUT`` seconds.

    The token stops working as soon as the password is set, because the hash includes it.
    """

    key_salt = "core.tokens.InvitationTokenGenerator"

    def check_token(self, user: User | None, token: str | None) -> bool:
        if not (user and token):
            return False
        try:
            ts_b36, _ = token.split("-")
            ts = base36_to_int(ts_b36)
        except ValueError:
            return False
        for secret in [self.secret, *self.secret_fallbacks]:
            if constant_time_compare(self._make_token_with_timestamp(user, ts, secret), token):
                break
        else:
            return False
        return (self._num_seconds(self._now()) - ts) <= settings.INVITATION_TIMEOUT


invitation_token_generator = InvitationTokenGenerator()
password_reset_token_generator = default_token_generator
