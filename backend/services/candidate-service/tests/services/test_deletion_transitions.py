from sqlalchemy import Table

from app.models.deletion_request import DeletionRequest
from app.models.enums import DeletionStatus
from app.services.deletion import DELETION_TRANSITIONS, OPEN_STATUSES


def test_terminal_statuses_have_no_outgoing_transition() -> None:
    sources = {frm for frm, _ in DELETION_TRANSITIONS}
    assert DeletionStatus.COMPLETED not in sources
    assert DeletionStatus.CANCELLED not in sources


def test_cancel_and_fulfil_leave_only_requested() -> None:
    assert {frm for frm, to in DELETION_TRANSITIONS if to is DeletionStatus.CANCELLED} == {
        DeletionStatus.REQUESTED
    }
    assert {frm for frm, to in DELETION_TRANSITIONS if to is DeletionStatus.ERASING} == {
        DeletionStatus.REQUESTED
    }


def test_open_index_predicate_matches_open_statuses() -> None:
    table = DeletionRequest.__table__
    assert isinstance(table, Table)
    index = next(i for i in table.indexes if i.name == "uq_deletion_request_open")
    predicate = str(index.dialect_options["postgresql"]["where"])
    for status in DeletionStatus:
        assert (f"'{status.value}'" in predicate) is (status in OPEN_STATUSES)
