import io
import pymupdf as fitz
from docx import Document
from PIL import Image, ImageDraw, ImageFont

TEXT = "The Tenant shall pay rent of fifty thousand rupees monthly."


def text_image(text=TEXT) -> Image.Image:
    img = Image.new("RGB", (1800, 220), "white")
    ImageDraw.Draw(img).text((30, 60), text, fill="black", font=ImageFont.load_default(size=56))
    return img


def png() -> bytes:
    b = io.BytesIO(); text_image().save(b, "PNG"); return b.getvalue()


def text_pdf() -> bytes:
    d = fitz.open(); d.new_page().insert_text((72, 100), TEXT); return d.tobytes(deflate=True)


def scanned_pdf() -> bytes:  # a page that contains only a picture of text
    d = fitz.open(); p = d.new_page(); p.insert_image(fitz.Rect(20, 50, 575, 120), stream=png()); return d.tobytes(deflate=True)


def docx() -> bytes:
    d = Document(); d.add_paragraph(TEXT)
    t = d.add_table(rows=1, cols=2); t.cell(0, 0).text = "Deposit"; t.cell(0, 1).text = "Two months"
    b = io.BytesIO(); d.save(b); return b.getvalue()


def blank_png() -> bytes:
    b = io.BytesIO(); Image.new("RGB", (400, 200), "white").save(b, "PNG"); return b.getvalue()


def docx_text(text: str) -> bytes:
    d = Document()
    for line in text.split("\n"): d.add_paragraph(line)
    b = io.BytesIO(); d.save(b); return b.getvalue()
