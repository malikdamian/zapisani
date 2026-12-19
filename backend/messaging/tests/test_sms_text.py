# ruff: noqa: RUF001
import pytest

from messaging.sms_text import count_sms, sms_text


@pytest.mark.parametrize(
    ("length", "parts"),
    [(0, 0), (1, 1), (160, 1), (161, 2), (306, 2), (307, 3), (1530, 10)],
)
def test_gsm7_parts(length, parts):
    count = count_sms("a" * length)

    assert (count.characters, count.parts, count.is_unicode) == (length, parts, False)


@pytest.mark.parametrize(("length", "parts"), [(70, 1), (71, 2), (134, 2), (135, 3)])
def test_unicode_parts(length, parts):
    count = count_sms("ą" * length)

    assert (count.characters, count.parts, count.unicode_characters) == (length, parts, ("ą",))


def test_extension_characters_take_two_places():
    assert count_sms("a" * 158 + "€").parts == 1
    assert count_sms("a" * 159 + "€").parts == 2
    assert count_sms("[]{}").characters == 8


def test_one_polish_letter_makes_the_whole_message_unicode():
    count = count_sms("a" * 70 + "ł")

    assert (count.characters, count.parts) == (71, 2)


def test_emoji_take_two_places():
    assert count_sms("😀").characters == 2


def test_polish_letters_and_typography_are_replaced_when_the_salon_wants_it():
    text = "Zażółć gęślą jaźń – „ŻÓŁW” … ’"

    assert sms_text(text, strip_diacritics=True) == 'Zazolc gesla jazn - "ZOLW" ... \''
    assert sms_text(text, strip_diacritics=False) == text


def test_a_stripped_text_is_counted_as_gsm7():
    text = sms_text("Dzień dobry Małgosiu! Przypominamy o wizycie.", strip_diacritics=True)

    assert count_sms(text).unicode_characters == ()


def test_characters_without_a_replacement_are_reported():
    count = count_sms(sms_text("Wizyta ✓ jutro", strip_diacritics=True))

    assert count.unicode_characters == ("✓",)
    assert count.parts == 1
