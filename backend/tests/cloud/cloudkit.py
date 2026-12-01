"""Helpers of the cloud Integration_Checks (infra-baseline 5.1; requirement 8.3).

Every check that fails says which interface differed and how: ``expect`` and ``poll`` build
that sentence, so a report reads ``object store: download returned 403, local returns 200``
and not just an assertion.
"""

import io
import time
import zipfile
from collections.abc import Callable

import httpx

_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/word/document.xml" '
    'ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
    "</Types>"
)
_ROOT_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" '
    'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
    'Target="word/document.xml"/></Relationships>'
)


def _escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def make_docx(lines: list[str]) -> bytes:
    """A DOCX with one paragraph per line, built from the standard library.

    The services detect a DOCX from its bytes (a zip holding ``word/document.xml``) and
    read it with python-docx, so this is the smallest file both accept.
    """
    paragraphs = "".join(
        f'<w:p><w:r><w:t xml:space="preserve">{_escape(line)}</w:t></w:r></w:p>' for line in lines
    )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paragraphs}</w:body></w:document>"
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _CONTENT_TYPES)
        archive.writestr("_rels/.rels", _ROOT_RELS)
        archive.writestr("word/document.xml", document)
    return buffer.getvalue()


def _snippet(response: httpx.Response) -> str:
    text = response.text.strip().replace("\n", " ")
    return text[:200] + ("..." if len(text) > 200 else "")


def expect(
    response: httpx.Response, status: int, interface: str, *, local: str | None = None
) -> httpx.Response:
    """The response, or an AssertionError naming the interface and the difference (8.3)."""
    if response.status_code != status:
        reference = f", local returns {local or status}"
        raise AssertionError(
            f"{interface}: returned {response.status_code} ({_snippet(response)}){reference}"
        )
    return response


def body(response: httpx.Response, interface: str) -> dict[str, object]:
    """The JSON object of a response, or an AssertionError naming the interface."""
    try:
        value = response.json()
    except ValueError:
        raise AssertionError(f"{interface}: the body is not JSON ({_snippet(response)})") from None
    if not isinstance(value, dict):
        raise AssertionError(
            f"{interface}: the body is {type(value).__name__}, local returns an object"
        )
    return value


def poll[T](
    fetch: Callable[[], T],
    done: Callable[[T], bool],
    *,
    timeout: float,
    interval: float,
    interface: str,
    waiting_for: str,
    describe: Callable[[T], str] = str,
) -> T:
    """Call ``fetch`` until ``done`` accepts its result, or fail naming what never happened."""
    deadline = time.monotonic() + timeout
    last = fetch()
    while not done(last):
        if time.monotonic() >= deadline:
            raise AssertionError(
                f"{interface}: {waiting_for} did not happen within {timeout:.0f}s; "
                f"last answer: {describe(last)}"
            )
        time.sleep(interval)
        last = fetch()
    return last
