"""The CV Parse_Status state machine: the transition table as data.

Pure: no FastAPI, no database. Callers persist the resulting status and append one
timeline entry per applied transition; a rejected transition changes nothing and
appends nothing (cv-upload-and-parsing, Requirement 6).
"""

from app.models.enums import ParseStatus
from app.services.errors import ParseTransitionNotPermitted

_P = ParseStatus

# The six permitted (from, to) transitions (Requirement 6.2). Confirmed appears
# only as a target, so it is terminal and reachable only from Parsed.
PERMITTED: frozenset[tuple[ParseStatus, ParseStatus]] = frozenset(
    {
        (_P.UPLOADED, _P.PARSING),
        (_P.PARSING, _P.PARSED),
        (_P.PARSING, _P.FAILED),
        (_P.PARSED, _P.CONFIRMED),
        (_P.FAILED, _P.PARSING),
        (_P.PARSED, _P.PARSING),
    }
)


class ParseStatusMachine:
    def can_transition(self, frm: ParseStatus, to: ParseStatus) -> bool:
        return (frm, to) in PERMITTED

    def transition(self, frm: ParseStatus, to: ParseStatus) -> ParseStatus:
        """Return the resulting status, or raise ParseTransitionNotPermitted (6.3)."""
        if not self.can_transition(frm, to):
            raise ParseTransitionNotPermitted(frm, to)
        return to
