"""What counts as a phone number in CV text (issue #82)."""

import pytest

from app.services.phone import find_phones, is_phone


@pytest.mark.parametrize(
    "text",
    ["050-1234567", "+972 50-123-4567", "+972501234567", "04-8123456", "054.123.4567"],
)
def test_phone_numbers(text: str) -> None:
    assert is_phone(text)


@pytest.mark.parametrize(
    "text",
    ["2021-2026", "2019 - 2021", "2019-21", "1999.2003", "2015 2018 2021", "12345678", "Python"],
)
def test_not_phone_numbers(text: str) -> None:
    assert not is_phone(text)


def test_find_phones_skips_year_ranges() -> None:
    text = "Acme 2021-2026, Beta 2018 - 2020. Call 050-1234567."
    assert [match.group() for match in find_phones(text)] == ["050-1234567"]
