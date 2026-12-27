import io, zipfile
from dataclasses import dataclass, field
import pymupdf as fitz  # PyMuPDF
import pytesseract
from docx import Document as DocxDocument
from PIL import Image
from .config import get_settings

MIN_PAGE_CHARS = 25  # fewer characters than this on a PDF page => treat as scanned and OCR it
MAX_PIXELS = 50_000_000
MAX_DOCX_UNZIPPED = 50 * 1024 * 1024


class ExtractionError(Exception):
    pass


class OCRUnavailableError(ExtractionError):
    pass


@dataclass
class Extracted:
    kind: str
    pages: list[dict] = field(default_factory=list)  # {page, text, ocr}
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(p["text"] for p in self.pages if p["text"])

    @property
    def ocr_used(self) -> bool:
        return any(p["ocr"] for p in self.pages)


def detect_kind(data: bytes) -> str | None:
    """Trust file contents, never the filename or the client-supplied content type."""
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                if "word/document.xml" in z.namelist():
                    return "docx"
        except zipfile.BadZipFile:
            return None
    return None


def _ocr(img: Image.Image) -> str:
    settings = get_settings()
    pytesseract.pytesseract.tesseract_cmd = settings.tesseract_cmd or "tesseract"
    try:
        return pytesseract.image_to_string(img, lang=settings.ocr_lang).strip()
    except pytesseract.TesseractNotFoundError as e:
        raise OCRUnavailableError(
            "OCR is unavailable because Tesseract is not installed or configured on the server."
        ) from e
    except pytesseract.TesseractError as e:
        raise OCRUnavailableError(
            f"OCR could not run with language '{settings.ocr_lang}'. "
            "Check that its Tesseract language data is installed and OCR_LANG is correct."
        ) from e


def _pdf(data: bytes, out: Extracted):
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as e:
        raise ExtractionError("This PDF is damaged and could not be opened.") from e
    if doc.needs_pass:
        raise ExtractionError("This PDF is password-protected. Remove the password and upload it again.")
    limit, ocr_pages, skipped = get_settings().ocr_max_pages, 0, 0
    for i, page in enumerate(doc, 1):
        text, ocr = page.get_text().strip(), False
        if len(text) < MIN_PAGE_CHARS:
            if ocr_pages < limit:
                pix = page.get_pixmap(dpi=200)
                text, ocr, ocr_pages = _ocr(Image.open(io.BytesIO(pix.tobytes("png")))), True, ocr_pages + 1
            else:
                skipped += 1
        out.pages.append({"page": i, "text": text, "ocr": ocr})
    if ocr_pages:
        out.warnings.append(f"{ocr_pages} page(s) had no selectable text and were read with OCR. OCR can contain mistakes.")
    if skipped:
        out.warnings.append(f"{skipped} scanned page(s) were not read because the OCR limit is {limit} pages.")


def _docx(data: bytes, out: Extracted):
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_DOCX_UNZIPPED:
                raise ExtractionError("This DOCX expands to an unsafe size and was rejected.")
        d = DocxDocument(io.BytesIO(data))
    except ExtractionError:
        raise
    except Exception as e:
        raise ExtractionError("This DOCX file is damaged and could not be opened.") from e
    parts = [p.text for p in d.paragraphs if p.text.strip()]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text.strip() for c in row.cells))
    out.pages.append({"page": 1, "text": "\n".join(parts).strip(), "ocr": False})
    out.warnings.append("DOCX files have no fixed pages, so page numbers are not available.")


def _image(data: bytes, out: Extracted):
    try:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_PIXELS:
            raise ExtractionError("This image is too large to process safely.")
        img = img.convert("RGB")
    except ExtractionError:
        raise
    except Exception as e:
        raise ExtractionError("This image could not be opened.") from e
    out.pages.append({"page": 1, "text": _ocr(img), "ocr": True})
    out.warnings.append("This image was read with OCR. OCR can contain mistakes.")


def extract(data: bytes, kind: str) -> Extracted:
    out = Extracted(kind=kind)
    {"pdf": _pdf, "docx": _docx, "png": _image, "jpg": _image}[kind](data, out)
    if not out.text.strip():
        out.warnings.append("No readable text was found. The document may be blank, too blurry or too low-resolution.")
    return out
