"""What counts as a phone number in CV text (issue #82).

A run of digits with spaces, dashes, dots or brackets is a phone number only
when it has at least nine digits (the shortest Israeli number, a landline with
its area code) and is not a list of years. Without these two rules a range of
years such as "2021-2026" was taken for a phone number: the stub extracted it as
the Candidate's phone, and a confirmed fact holding it was dropped as a contact
detail.
"""

import re
from collections.abc import Iterator

# A candidate span; is_phone decides whether it is one.
PHONE_SPAN = re.compile(r"\+?\d[\d\s().-]{6,}\d")
_MIN_DIGITS = 9
# Years from 1900 to 2099, separated by anything a span may hold, with an optional
# two-digit end year ("2019-21").
_YEARS = re.compile(r"(?:19|20)\d\d(?:[\s().-]+(?:(?:19|20)\d\d|\d\d))*")


def is_phone(text: str) -> bool:
    """Whether the whole of ``text`` reads as a phone number."""
    stripped = text.strip()
    if not PHONE_SPAN.fullmatch(stripped):
        return False
    if sum(char.isdigit() for char in stripped) < _MIN_DIGITS:
        return False
    return not _YEARS.fullmatch(stripped)


def find_phones(text: str) -> Iterator[re.Match[str]]:
    """The phone numbers in ``text``, in order; year ranges and short runs skipped."""
    return (match for match in PHONE_SPAN.finditer(text) if is_phone(match.group()))
