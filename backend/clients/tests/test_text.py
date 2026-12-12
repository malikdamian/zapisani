import pytest

from clients.text import fold, normalise_phone


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("601 234 567", "+48601234567"),
        ("601-234-567", "+48601234567"),
        ("601234567", "+48601234567"),
        ("+48 601 234 567", "+48601234567"),
        ("0048 601 234 567", "+48601234567"),
        ("(+48) 601.234.567", "+48601234567"),
        ("+49 151 2345 6789", "+4915123456789"),
        ("", ""),
        ("   ", ""),
        ("123123123", ""),
        ("123 123 123", ""),
        ("+48 123 123 123", ""),
    ],
)
def test_phone_numbers_are_stored_as_e164(typed, stored):
    assert normalise_phone(typed) == stored


@pytest.mark.parametrize("typed", ["60123456", "48601234567", "601 234 56a", "+48", "tel. 601"])
def test_anything_else_is_not_a_phone_number(typed):
    with pytest.raises(ValueError):
        normalise_phone(typed)


def test_fold_ignores_case_and_polish_characters():
    assert fold("Łucja Żółćińska-Węgrzyn") == "lucja zolcinska-wegrzyn"
