"""The transition rules as data: an exhaustive 9x9 matrix per actor (Requirement 3)."""

import itertools

import pytest

from app.services.transitions import (
    ACTIVE,
    SELF_REPORT,
    SUBMISSION_STATUSES,
    SYSTEM_RULES,
    TERMINAL,
    ActorKind,
    ApplicationStatus,
    allowed_targets,
    decide,
)

S = ApplicationStatus
ALL_PAIRS = list(itertools.product(S, S))

EXPECTED_SELF_REPORT = {
    (S.INTERESTED, S.SUBMITTED),
    (S.INTERESTED, S.WITHDRAWN),
    (S.SUBMITTED, S.INTERVIEWING),
    (S.SUBMITTED, S.REJECTED),
    (S.SUBMITTED, S.WITHDRAWN),
    (S.INTERVIEWING, S.OFFER),
    (S.INTERVIEWING, S.REJECTED),
    (S.INTERVIEWING, S.WITHDRAWN),
    (S.OFFER, S.HIRED),
    (S.OFFER, S.DECLINED_BY_CANDIDATE),
    (S.OFFER, S.WITHDRAWN),
    (S.STALE, S.SUBMITTED),
    (S.STALE, S.INTERVIEWING),
    (S.STALE, S.OFFER),
    (S.STALE, S.REJECTED),
    (S.STALE, S.WITHDRAWN),
}


def test_there_are_nine_statuses_and_the_tables_are_data() -> None:
    assert len(S) == 9
    assert isinstance(SELF_REPORT, frozenset)
    assert isinstance(SYSTEM_RULES, frozenset)
    assert len(SELF_REPORT) == 16
    assert set(SELF_REPORT) == EXPECTED_SELF_REPORT
    assert set(SYSTEM_RULES) == {(S.SUBMITTED, S.STALE)}


def test_status_sets() -> None:
    assert {S.HIRED, S.REJECTED, S.WITHDRAWN, S.DECLINED_BY_CANDIDATE} == TERMINAL
    assert {S.INTERESTED, S.SUBMITTED, S.INTERVIEWING, S.OFFER} == ACTIVE
    assert {S.SUBMITTED, S.INTERVIEWING, S.OFFER, S.HIRED} == SUBMISSION_STATUSES
    assert S.STALE not in ACTIVE and S.STALE not in TERMINAL


@pytest.mark.parametrize(("frm", "to"), ALL_PAIRS)
def test_candidate_matrix(frm: S, to: S) -> None:
    assert decide(ActorKind.CANDIDATE, frm, to) is ((frm, to) in EXPECTED_SELF_REPORT)


@pytest.mark.parametrize(("frm", "to"), ALL_PAIRS)
def test_system_matrix(frm: S, to: S) -> None:
    assert decide(ActorKind.SYSTEM, frm, to) is ((frm, to) == (S.SUBMITTED, S.STALE))


@pytest.mark.parametrize(("frm", "to"), ALL_PAIRS)
def test_admin_matrix(frm: S, to: S) -> None:
    assert decide(ActorKind.HL_ADMIN, frm, to) is (to is not S.STALE and to is not frm)


@pytest.mark.parametrize("terminal", sorted(TERMINAL))
def test_candidate_cannot_leave_a_terminal_status(terminal: S) -> None:
    assert allowed_targets(ActorKind.CANDIDATE, terminal) == frozenset()


def test_only_system_moves_submitted_to_stale() -> None:
    assert decide(ActorKind.SYSTEM, S.SUBMITTED, S.STALE)
    assert not decide(ActorKind.CANDIDATE, S.SUBMITTED, S.STALE)
    assert not decide(ActorKind.HL_ADMIN, S.SUBMITTED, S.STALE)


def test_no_actor_other_than_candidate_or_admin_reaches_rejected_or_hired() -> None:
    for frm in S:
        targets = allowed_targets(ActorKind.SYSTEM, frm)
        assert S.REJECTED not in targets and S.HIRED not in targets


def test_allowed_targets() -> None:
    assert allowed_targets(ActorKind.CANDIDATE, S.INTERESTED) == {S.SUBMITTED, S.WITHDRAWN}
    assert allowed_targets(ActorKind.CANDIDATE, S.STALE) == {
        S.SUBMITTED,
        S.INTERVIEWING,
        S.OFFER,
        S.REJECTED,
        S.WITHDRAWN,
    }
    assert allowed_targets(ActorKind.HL_ADMIN, S.HIRED) == set(S) - {S.HIRED, S.STALE}
