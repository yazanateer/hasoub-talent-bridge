"""Search words on the public routes never reach the access log (NFR 2.2)."""

import logging

from app.core.logging import DropPublicQueryString


def _record(target: str) -> logging.LogRecord:
    return logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("1.2.3.4:5", "GET", target, "1.1", 200),
        None,
    )


def test_public_query_strings_are_cut() -> None:
    record = _record("/public/jobs?q=python+haifa")
    assert DropPublicQueryString().filter(record) is True
    assert record.getMessage() == '1.2.3.4:5 - "GET /public/jobs HTTP/1.1" 200'


def test_other_routes_are_untouched() -> None:
    record = _record("/candidate/jobs?q=python")
    DropPublicQueryString().filter(record)
    assert "q=python" in record.getMessage()
