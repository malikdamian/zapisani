# ruff: noqa: RUF001
"""What an SMS costs: the text as it is sent and how many parts SMSAPI bills for it.

One part holds 160 GSM-7 characters, or 70 when any character is outside GSM-7 (Polish letters
are); a longer text is split into parts of 153 or 67. The characters of the GSM-7 extension
table take two places each.
"""

from dataclasses import dataclass

# GSM 03.38 basic character set (without the escape character).
GSM7_BASIC = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM7_EXTENSION = frozenset("^{}\\[~]|€\f")

POLISH_LETTERS = str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ", "acelnoszzACELNOSZZ")
# Typographic characters people paste from text editors, written with GSM-7 characters.
TYPOGRAPHY = str.maketrans(
    {
        "„": '"',
        "”": '"',
        "“": '"',
        "‘": "'",
        "’": "'",
        "–": "-",
        "—": "-",
        "…": "...",
        "\u00a0": " ",
    }
)

GSM7_SINGLE, GSM7_MULTI = 160, 153
UNICODE_SINGLE, UNICODE_MULTI = 70, 67


@dataclass(frozen=True)
class SmsCount:
    characters: int
    parts: int
    # The characters outside GSM-7 that shorten every part to 70 / 67 characters.
    unicode_characters: tuple[str, ...]

    @property
    def is_unicode(self) -> bool:
        return bool(self.unicode_characters)


def sms_text(text: str, strip_diacritics: bool) -> str:
    """The text as it is sent: without Polish letters and typographic quotes and dashes when the
    salon sends SMS without Polish letters."""
    if not strip_diacritics:
        return text
    return text.translate(POLISH_LETTERS).translate(TYPOGRAPHY)


def count_sms(text: str) -> SmsCount:
    unicode_characters = tuple(
        sorted({char for char in text if char not in GSM7_BASIC and char not in GSM7_EXTENSION})
    )
    if unicode_characters:
        # UCS-2: characters outside the Basic Multilingual Plane (emoji) take two places.
        length = len(text.encode("utf-16-le")) // 2
        single, multi = UNICODE_SINGLE, UNICODE_MULTI
    else:
        length = sum(2 if char in GSM7_EXTENSION else 1 for char in text)
        single, multi = GSM7_SINGLE, GSM7_MULTI
    if length == 0:
        parts = 0
    elif length <= single:
        parts = 1
    else:
        parts = -(-length // multi)
    return SmsCount(characters=length, parts=parts, unicode_characters=unicode_characters)
