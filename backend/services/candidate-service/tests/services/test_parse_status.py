import itertools

import pytest

from app.models.enums import ParseStatus
from app.services.errors import ParseTransitionNotPermitted
from app.services.parse_status import PERMITTED, ParseStatusMachine

_P = ParseStatus
EXPECTED = {
    (_P.UPLOADED, _P.PARSING),
    (_P.PARSING, _P.PARSED),
    (_P.PARSING, _P.FAILED),
    (_P.PARSED, _P.CONFIRMED),
    (_P.FAILED, _P.PARSING),
    (_P.PARSED, _P.PARSING),
}


def test_parse_status_has_exactly_five_values() -> None:
    values = [s.value for s in ParseStatus]
    assert values == ["Uploaded", "Parsing", "Parsed", "Confirmed", "Failed"]


def test_permitted_set_is_exactly_the_six_transitions() -> None:
    assert set(PERMITTED) == EXPECTED


@pytest.mark.parametrize(("frm", "to"), list(itertools.product(ParseStatus, ParseStatus)))
def test_transition_applies_only_permitted_pairs(frm: ParseStatus, to: ParseStatus) -> None:
    machine = ParseStatusMachine()
    if (frm, to) in EXPECTED:
        assert machine.transition(frm, to) is to
    else:
        with pytest.raises(ParseTransitionNotPermitted) as exc_info:
            machine.transition(frm, to)
        assert exc_info.value.current is frm


def test_confirmed_is_reachable_only_from_parsed() -> None:
    assert {frm for frm, to in PERMITTED if to is _P.CONFIRMED} == {_P.PARSED}
