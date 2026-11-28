"""Access-log hygiene (public-job-board NFR 2.2).

Uvicorn's access log prints the full request target. On the public job routes
the query string holds a Visitor's search words, so it is cut off before the
line is written; other routes are untouched.
"""

import logging

PUBLIC_PREFIX = "/public/"


class DropPublicQueryString(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            target = args[2]
            if target.startswith(PUBLIC_PREFIX) and "?" in target:
                record.args = (*args[:2], target.split("?", 1)[0], *args[3:])
        return True


def install_access_log_filter() -> None:
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, DropPublicQueryString) for f in access.filters):
        access.addFilter(DropPublicQueryString())
