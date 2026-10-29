"""Raw_Extraction: direct text extraction with OCR_Fallback (cv-upload-and-parsing 4.1-4.3).

PDF text comes from pypdfium2 and DOCX text from python-docx. When the direct text
is shorter than OCR_SUFFICIENCY_THRESHOLD (a scanned or image-only document), the
page images (PDF) or embedded images (DOCX) are OCR'd with Tesseract using the
English, Hebrew and Arabic packs. Text is kept as extracted, in any of the three
scripts. Synchronous and CPU-bound: the worker runs it in a thread.
"""

import io
import logging
import zipfile
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Protocol

import docx
import pypdfium2 as pdfium
import pytesseract
from PIL import Image

logger = logging.getLogger(__name__)

PDF_TYPE = "application/pdf"
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
OCR_LANGUAGES = "eng+heb+ara"
# Render scale for OCR: 72 dpi * 4 ~ 300 dpi.
_OCR_RENDER_SCALE = 4


class UnreadableDocument(Exception):
    """The file is corrupt, unsupported or yields no usable text (Requirement 8.1)."""


class OcrUnavailable(Exception):
    """The OCR engine is not installed or failed."""


class OcrEngine(Protocol):
    def image_to_text(self, image: Image.Image) -> str: ...


class TesseractOcr:
    def image_to_text(self, image: Image.Image) -> str:
        try:
            text: str = pytesseract.image_to_string(image, lang=OCR_LANGUAGES)
        except (pytesseract.TesseractNotFoundError, pytesseract.TesseractError) as exc:
            raise OcrUnavailable(str(exc)) from exc
        return text


@dataclass(frozen=True)
class TextResult:
    text: str
    used_ocr: bool


def _pdf_text(data: bytes) -> str:
    try:
        pdf = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as exc:
        raise UnreadableDocument("unreadable PDF") from exc
    try:
        texts: list[str] = []
        for page in pdf:
            textpage = page.get_textpage()
            texts.append(textpage.get_text_range())
            textpage.close()
            page.close()
        return "\n".join(texts)
    finally:
        pdf.close()


def _pdf_images(data: bytes) -> Iterator[Image.Image]:
    pdf = pdfium.PdfDocument(data)
    try:
        for page in pdf:
            yield page.render(scale=_OCR_RENDER_SCALE).to_pil()
            page.close()
    finally:
        pdf.close()


def _docx_text(data: bytes) -> str:
    try:
        document = docx.Document(io.BytesIO(data))
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise UnreadableDocument("unreadable DOCX") from exc
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(part for part in parts if part.strip())


def _docx_images(data: bytes) -> Iterator[Image.Image]:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in archive.namelist():
            if name.startswith("word/media/"):
                try:
                    image = Image.open(io.BytesIO(archive.read(name)))
                    image.load()
                except OSError:
                    continue
                yield image


def extract_text(data: bytes, file_type: str, *, ocr_threshold: int, ocr: OcrEngine) -> TextResult:
    """Produce the Raw_Extraction text, applying OCR below ``ocr_threshold`` chars (4.2)."""
    if file_type == PDF_TYPE:
        direct = _pdf_text(data)
        images = _pdf_images
    elif file_type == DOCX_TYPE:
        direct = _docx_text(data)
        images = _docx_images
    else:
        raise UnreadableDocument(f"unsupported file type {file_type!r}")

    direct = direct.strip()
    if len(direct) >= ocr_threshold:
        return TextResult(text=direct, used_ocr=False)
    try:
        ocr_text = "\n".join(ocr.image_to_text(image) for image in images(data)).strip()
    except OcrUnavailable:
        logger.warning("OCR fallback unavailable; keeping %d chars of direct text", len(direct))
        ocr_text = ""
    if len(ocr_text) > len(direct):
        return TextResult(text=ocr_text, used_ocr=True)
    if not direct:
        raise UnreadableDocument("no extractable text")
    return TextResult(text=direct, used_ocr=False)
