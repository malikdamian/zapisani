"""Phone numbers and search text of clients (step 2 spec, DECISIONS "Clients")."""

import re
import unicodedata

from django.db.models import Model, QuerySet

# Beautymanago's way of writing "no phone".
PLACEHOLDER_PHONE = "+48123123123"
_SEPARATORS = re.compile(r"[\s\-().]")
_PHONE = re.compile(r"\+\d{8,15}")
# A query of digits and phone punctuation only searches the phone numbers.
_PHONE_QUERY = re.compile(r"[\d\s+\-().]+")


def normalise_phone(value: str) -> str:
    """The number as E.164 (``+48601234567``), or "" for no phone.

    Spaces and dashes are removed, a 9-digit number gets +48 and ``00`` becomes ``+``.
    Raises ``ValueError`` for anything that is not a phone number.
    """
    number = _SEPARATORS.sub("", value)
    if number.startswith("00"):
        number = "+" + number[2:]
    if number.isdigit() and len(number) == 9:
        number = "+48" + number
    if not number or number == PLACEHOLDER_PHONE:
        return ""
    if not _PHONE.fullmatch(number):
        raise ValueError(value)
    return number


def fold(text: str) -> str:
    """Lowercase without diacritics, so "Łucja" and "lucja" compare equal."""
    decomposed = unicodedata.normalize("NFKD", text.lower().replace("ł", "l"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def search_text(*parts: str) -> str:
    return fold(" ".join(part for part in parts if part))


def phone_digits(query: str) -> str:
    """The digits of a query that is only a (part of a) phone number, otherwise ""."""
    return re.sub(r"\D", "", query) if _PHONE_QUERY.fullmatch(query.strip()) else ""


def search[M: Model](queryset: QuerySet[M], query: str) -> QuerySet[M]:
    """Clients whose name, e-mail or phone matches every word of the query.

    Digits alone match any part of the phone ("601 2" finds +48601234567).
    """
    query = query.strip()
    if not query:
        return queryset
    if _PHONE_QUERY.fullmatch(query):
        digits = re.sub(r"\D", "", query)
        return queryset.filter(phone__contains=digits) if digits else queryset
    for word in fold(query).split():
        queryset = queryset.filter(search_text__contains=word)
    return queryset
