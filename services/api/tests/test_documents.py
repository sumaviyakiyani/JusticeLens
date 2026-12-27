import os
from app.config import get_settings
from . import samples


def up(client, h, data, name="f.bin"):
    return client.post("/api/documents/upload", files={"file": (name, data)}, headers=h)


def test_text_pdf_no_ocr(client, alice):
    r = up(client, alice, samples.text_pdf(), "lease.pdf")
    assert r.status_code == 201
    j = r.json(); d = client.get(f"/api/documents/{j['id']}", headers=alice).json()
    assert j["kind"] == "pdf" and not j["ocr_used"] and "fifty thousand rupees" in d["text"]


def test_scanned_pdf_uses_ocr(client, alice):
    j = up(client, alice, samples.scanned_pdf(), "scan.pdf").json()
    d = client.get(f"/api/documents/{j['id']}", headers=alice).json()
    assert j["ocr_used"] and "rupees" in d["text"].lower() and any("OCR" in w for w in j["warnings"])


def test_docx_text_and_tables(client, alice):
    j = up(client, alice, samples.docx(), "c.docx").json()
    t = client.get(f"/api/documents/{j['id']}", headers=alice).json()["text"]
    assert "fifty thousand rupees" in t and "Deposit | Two months" in t


def test_png_ocr(client, alice):
    j = up(client, alice, samples.png(), "c.png").json()
    assert j["kind"] == "png" and "rupees" in client.get(f"/api/documents/{j['id']}", headers=alice).json()["text"].lower()


def test_missing_tesseract_returns_service_unavailable(client, alice, monkeypatch):
    import pytesseract

    def unavailable(*args, **kwargs):
        raise pytesseract.TesseractNotFoundError()

    monkeypatch.setattr("app.extraction.pytesseract.image_to_string", unavailable)
    response = client.post(
        "/api/documents/upload",
        files={"file": ("c.png", samples.png())},
        headers=alice,
    )
    assert response.status_code == 503
    assert "Tesseract" in response.json()["detail"]


def test_missing_tesseract_language_returns_service_unavailable(client, alice, monkeypatch):
    import pytesseract

    def unavailable(*args, **kwargs):
        raise pytesseract.TesseractError(1, "Error opening language data")

    monkeypatch.setattr("app.extraction.pytesseract.image_to_string", unavailable)
    response = client.post(
        "/api/documents/upload",
        files={"file": ("c.png", samples.png())},
        headers=alice,
    )
    assert response.status_code == 503
    assert "language data" in response.json()["detail"]


def test_unreadable_image_is_reported_not_hidden(client, alice):
    j = up(client, alice, samples.blank_png(), "blank.png").json()
    assert j["status"] == "unreadable" and any("No readable text" in w for w in j["warnings"])


def test_rejects_wrong_type_even_with_pdf_name(client, alice):
    assert up(client, alice, b"just some text", "evil.pdf").status_code == 415
    assert up(client, alice, b"MZ\x90\x00 fake exe", "x.png").status_code == 415


def test_rejects_corrupt_and_empty_and_oversize(client, alice):
    assert up(client, alice, b"%PDF-1.7 garbage that is not a pdf", "a.pdf").status_code == 422
    assert up(client, alice, b"", "e.pdf").status_code == 422
    assert up(client, alice, b"%PDF-" + b"0" * (1024 * 1024 + 10), "big.pdf").status_code == 413


def test_upload_requires_auth(client):
    assert client.post("/api/documents/upload", files={"file": ("a.pdf", samples.text_pdf())}).status_code == 401


def test_user_isolation(client, alice, bob):
    doc = up(client, alice, samples.text_pdf(), "private.pdf").json()
    assert client.get(f"/api/documents/{doc['id']}", headers=bob).status_code == 404
    assert client.delete(f"/api/documents/{doc['id']}", headers=bob).status_code == 404
    assert doc["id"] not in [d["id"] for d in client.get("/api/documents", headers=bob).json()]
    assert client.get(f"/api/documents/{doc['id']}", headers=alice).status_code == 200


def test_delete_removes_row_and_file(client, alice):
    doc = up(client, alice, samples.text_pdf(), "x.pdf").json()
    before = set(os.listdir(get_settings().storage_dir))
    assert client.delete(f"/api/documents/{doc['id']}", headers=alice).status_code == 204
    assert len(set(os.listdir(get_settings().storage_dir))) == len(before) - 1
    assert client.get(f"/api/documents/{doc['id']}", headers=alice).status_code == 404


def test_filename_is_sanitised(client, alice):
    j = up(client, alice, samples.text_pdf(), "../../etc/pass<wd>.pdf").json()
    assert "/" not in j["filename"] and "<" not in j["filename"]
