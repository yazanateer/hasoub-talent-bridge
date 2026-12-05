"""The Referral_Transition_Table as data: all 4 x 4 x 3 = 48 combinations (3.2, 13.3).

Feature: referral-requests, Property 1: For all (frm, to, actor) combinations,
decide() is True iff the triple is in TRANSITIONS.
"""

import ast
import itertools
from pathlib import Path

import pytest

from app.services import referral_transitions
from app.services.referral_transitions import (
    ACTIVE,
    TERMINAL,
    TRANSITIONS,
    ReferralActorKind,
    ReferralStatus,
    allowed_targets,
    decide,
    role_may_target,
)

S = ReferralStatus
A = ReferralActorKind

EXPECTED = {
    (S.REQUESTED, S.SENT_TO_REFERRER, A.HL_ADMIN),
    (S.REQUESTED, S.DECLINED, A.HL_ADMIN),
    (S.SENT_TO_REFERRER, S.REFERRED, A.REFERRER),
    (S.SENT_TO_REFERRER, S.DECLINED, A.REFERRER),
    (S.SENT_TO_REFERRER, S.DECLINED, A.HL_ADMIN),
}
ALL = list(itertools.product(S, S, A))


def test_the_combination_space_is_48() -> None:
    assert len(ALL) == 48
    assert len(set(TRANSITIONS)) == 5


def test_table_is_exactly_the_five_rows() -> None:
    assert set(TRANSITIONS) == EXPECTED


@pytest.mark.parametrize(("frm", "to", "actor"), ALL)
def test_decide_is_true_only_for_table_rows(
    frm: ReferralStatus, to: ReferralStatus, actor: ReferralActorKind
) -> None:
    assert decide(actor, frm, to) is ((frm, to, actor) in EXPECTED)


def test_43_combinations_are_rejected() -> None:
    assert sum(not decide(actor, frm, to) for frm, to, actor in ALL) == 43


@pytest.mark.parametrize(("status", "actor"), list(itertools.product(S, A)))
def test_same_status_is_never_permitted(status: ReferralStatus, actor: ReferralActorKind) -> None:
    assert not decide(actor, status, status)


@pytest.mark.parametrize(("frm", "to", "actor"), list(itertools.product(TERMINAL, S, A)))
def test_nothing_leaves_a_terminal_status(
    frm: ReferralStatus, to: ReferralStatus, actor: ReferralActorKind
) -> None:
    assert not decide(actor, frm, to)


@pytest.mark.parametrize(("frm", "to"), list(itertools.product(S, S)))
def test_the_candidate_is_never_permitted(frm: ReferralStatus, to: ReferralStatus) -> None:
    assert not decide(A.CANDIDATE, frm, to)
    assert not role_may_target(A.CANDIDATE, to)


def test_status_sets() -> None:
    assert {S.REFERRED, S.DECLINED} == TERMINAL
    assert {S.REQUESTED, S.SENT_TO_REFERRER} == ACTIVE
    assert set(S) == TERMINAL | ACTIVE and not (TERMINAL & ACTIVE)


def test_allowed_targets() -> None:
    assert allowed_targets(A.HL_ADMIN, S.REQUESTED) == {S.SENT_TO_REFERRER, S.DECLINED}
    assert allowed_targets(A.HL_ADMIN, S.SENT_TO_REFERRER) == {S.DECLINED}
    assert allowed_targets(A.REFERRER, S.SENT_TO_REFERRER) == {S.REFERRED, S.DECLINED}
    assert allowed_targets(A.REFERRER, S.REQUESTED) == frozenset()
    for status in TERMINAL:
        for actor in A:
            assert allowed_targets(actor, status) == frozenset()


def test_role_may_target() -> None:
    assert role_may_target(A.HL_ADMIN, S.SENT_TO_REFERRER)
    assert role_may_target(A.HL_ADMIN, S.DECLINED)
    assert not role_may_target(A.HL_ADMIN, S.REFERRED)
    assert role_may_target(A.REFERRER, S.REFERRED)
    assert role_may_target(A.REFERRER, S.DECLINED)
    assert not role_may_target(A.REFERRER, S.SENT_TO_REFERRER)
    for actor in A:
        assert not role_may_target(actor, S.REQUESTED)


def test_module_is_pure() -> None:
    """No FastAPI, database or clock import (design: pure module)."""
    source = Path(referral_transitions.__file__).read_text("utf-8")
    imported = {
        alias.name.split(".")[0]
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Import | ast.ImportFrom)
        for alias in (
            node.names if isinstance(node, ast.Import) else [ast.alias(node.module or "")]
        )
    }
    assert imported <= {"enum"}
