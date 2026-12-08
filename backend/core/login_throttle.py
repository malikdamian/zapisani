"""Lock login after repeated failures (counters live in the cache, i.e. Redis).

Two counters: one per e-mail + IP address (stops guessing one password), one per IP address
(slows down trying many e-mails). A successful login clears the e-mail + IP counter.
"""

from django.conf import settings
from django.core.cache import cache


def _keys(email: str, ip: str) -> tuple[str, str]:
    return f"login-fail:{email}:{ip}", f"login-fail-ip:{ip}"


def is_locked(email: str, ip: str) -> bool:
    pair_key, ip_key = _keys(email, ip)
    return (
        int(cache.get(pair_key, 0)) >= settings.LOGIN_FAILURE_LIMIT
        or int(cache.get(ip_key, 0)) >= settings.LOGIN_FAILURE_LIMIT_PER_IP
    )


def record_failure(email: str, ip: str) -> None:
    for key in _keys(email, ip):
        # add() only sets the key (with the lockout timeout) when it does not exist yet.
        cache.add(key, 0, timeout=settings.LOGIN_LOCKOUT_SECONDS)
        try:
            cache.incr(key)
        except ValueError:  # The key expired between add() and incr().
            cache.set(key, 1, timeout=settings.LOGIN_LOCKOUT_SECONDS)


def clear(email: str, ip: str) -> None:
    cache.delete(_keys(email, ip)[0])
