import pytest
from PIL import Image

from app.services.text_extraction import (
    DOCX_TYPE,
    PDF_TYPE,
    OcrUnavailable,
    TesseractOcr,
    UnreadableDocument,
    extract_text,
)
from tests.fixtures.documents import docx_with_paragraphs, pdf_with_text


class FakeOcr:
    def __init__(self, text: str = "", *, available: bool = True) -> None:
        self.text = text
        self.available = available
        self.calls = 0

    def image_to_text(self, image: Image.Image) -> str:
        self.calls += 1
        if not self.available:
            raise OcrUnavailable("tesseract not installed")
        return self.text


LINES = ["Dana Levi", "dana.levi@example.com", "Python developer with 5 years of SQL"]


def test_pdf_text_is_extracted_without_ocr_above_threshold() -> None:
    ocr = FakeOcr("should not be used")
    result = extract_text(pdf_with_text(LINES), PDF_TYPE, ocr_threshold=20, ocr=ocr)
    assert not result.used_ocr and ocr.calls == 0
    for line in LINES:
        assert line in result.text


def test_image_only_pdf_falls_back_to_ocr() -> None:
    ocr = FakeOcr("דנה לוי מפתחת Python")
    result = extract_text(pdf_with_text([]), PDF_TYPE, ocr_threshold=40, ocr=ocr)
    assert result.used_ocr and result.text == "דנה לוי מפתחת Python"
    assert ocr.calls == 1


def test_short_text_below_threshold_triggers_ocr() -> None:
    ocr = FakeOcr("Dana Levi, full scanned CV text that is longer")
    result = extract_text(pdf_with_text(["Dana"]), PDF_TYPE, ocr_threshold=40, ocr=ocr)
    assert result.used_ocr and ocr.calls == 1


def test_ocr_unavailable_keeps_short_direct_text_or_fails_when_none() -> None:
    down = FakeOcr(available=False)
    kept = extract_text(pdf_with_text(["Dana"]), PDF_TYPE, ocr_threshold=40, ocr=down)
    assert kept.text == "Dana" and not kept.used_ocr
    with pytest.raises(UnreadableDocument):
        extract_text(pdf_with_text([]), PDF_TYPE, ocr_threshold=40, ocr=down)


@pytest.mark.parametrize(
    "paragraphs",
    [
        ["Dana Levi", "Backend engineer, Python and SQL"],
        ["دانة ليفي", "مهندسة برمجيات خبرة في Python"],
        ["דנה לוי", "מהנדסת תוכנה עם ניסיון ב-Python"],
    ],
)
def test_docx_preserves_english_arabic_and_hebrew(paragraphs: list[str]) -> None:
    result = extract_text(
        docx_with_paragraphs(paragraphs), DOCX_TYPE, ocr_threshold=10, ocr=FakeOcr()
    )
    assert result.text == "\n".join(paragraphs)
    assert not result.used_ocr


@pytest.mark.parametrize(
    ("data", "file_type"),
    [(b"%PDF-1.7 garbage", PDF_TYPE), (b"PK\x03\x04broken", DOCX_TYPE), (b"x", "text/plain")],
)
def test_corrupt_or_unsupported_files_are_unreadable(data: bytes, file_type: str) -> None:
    with pytest.raises(UnreadableDocument):
        extract_text(data, file_type, ocr_threshold=10, ocr=FakeOcr("text from ocr"))


def test_tesseract_engine_reports_unavailability() -> None:
    import shutil

    if shutil.which("tesseract"):
        pytest.skip("tesseract is installed")
    with pytest.raises(OcrUnavailable):
        TesseractOcr().image_to_text(Image.new("RGB", (10, 10)))
