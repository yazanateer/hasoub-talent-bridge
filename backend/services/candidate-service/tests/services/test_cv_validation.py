import pytest

from app.services.cv import DOCX_TYPE, PDF_TYPE, detect_file_type, validate_cv_file
from app.services.errors import CvFileTooLarge, EmptyCvFile, UnsupportedCvFileType
from tests.fakes.cv import PDF_BYTES, docx_bytes


def test_accepts_pdf_and_docx_by_content() -> None:
    assert validate_cv_file(PDF_BYTES, max_bytes=10_000) == PDF_TYPE
    assert validate_cv_file(docx_bytes(), max_bytes=10_000) == DOCX_TYPE


@pytest.mark.parametrize(
    "data",
    [b"hello world", b"PK\x03\x04not a zip", b"\x89PNG\r\n\x1a\n" + b"0" * 20],
)
def test_rejects_other_types_naming_the_type_rule(data: bytes) -> None:
    with pytest.raises(UnsupportedCvFileType) as exc_info:
        validate_cv_file(data, max_bytes=10_000)
    assert exc_info.value.field == "file"


def test_rejects_a_zip_that_is_not_docx() -> None:
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("other.txt", "x")
    assert detect_file_type(buffer.getvalue()) is None


def test_rejects_oversize_naming_the_maximum() -> None:
    with pytest.raises(CvFileTooLarge) as exc_info:
        validate_cv_file(PDF_BYTES, max_bytes=len(PDF_BYTES) - 1)
    assert exc_info.value.max_bytes == len(PDF_BYTES) - 1
    assert validate_cv_file(PDF_BYTES, max_bytes=len(PDF_BYTES)) == PDF_TYPE


def test_rejects_zero_bytes() -> None:
    with pytest.raises(EmptyCvFile):
        validate_cv_file(b"", max_bytes=10_000)
