import hashlib, os, re, uuid
from fastapi import APIRouter, Depends, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..config import get_settings
from ..db import get_db
from ..deps import current_user
from ..extraction import OCRUnavailableError, ExtractionError, detect_kind, extract
from ..models import Document, User
from ..storage import LocalPrivateStorage

router = APIRouter(prefix="/api/documents", tags=["documents"])


class DocumentOut(BaseModel):
    id: str
    filename: str
    kind: str
    size_bytes: int
    status: str
    page_count: int
    ocr_used: bool
    warnings: list[str]
    created_at: str
    text_preview: str


class DocumentDetail(DocumentOut):
    text: str
    pages: list[dict]


def _out(d: Document, full: bool = False):
    base = dict(id=str(d.id), filename=d.filename, kind=d.kind, size_bytes=d.size_bytes, status=d.status,
                page_count=d.page_count, ocr_used=d.ocr_used, warnings=d.warnings,
                created_at=d.created_at.isoformat(), text_preview=d.text[:400])
    return DocumentDetail(**base, text=d.text, pages=d.pages) if full else DocumentOut(**base)


def owned(db: Session, user: User, doc_id: str) -> Document:
    """Every document lookup is scoped to the signed-in user; other people's IDs look like 404s."""
    try:
        d = db.get(Document, uuid.UUID(doc_id))
    except ValueError:
        d = None
    if not d or d.user_id != user.id:
        raise HTTPException(404, "Document not found.")
    return d


@router.post("/upload", status_code=201, response_model=DocumentOut)
def upload(file: UploadFile, user: User = Depends(current_user), db: Session = Depends(get_db)):
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = file.file.read(limit + 1)  # sync route: OCR runs in a worker thread, not the event loop
    if len(data) > limit:
        raise HTTPException(413, f"File is larger than {get_settings().max_upload_mb} MB.")
    if not data:
        raise HTTPException(422, "The file is empty.")
    kind = detect_kind(data)
    if not kind:
        raise HTTPException(415, "Unsupported file. Upload a PDF, DOCX, JPG or PNG.")
    try:
        ex = extract(data, kind)
    except OCRUnavailableError as e:
        raise HTTPException(503, str(e))
    except ExtractionError as e:
        raise HTTPException(422, str(e))
    name = re.sub(r"[^\w.\- ]", "_", os.path.basename(file.filename or "document"))[:200] or "document"
    key = uuid.uuid4().hex
    LocalPrivateStorage().save(key, data)
    doc = Document(user_id=user.id, filename=name, kind=kind, size_bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
                   storage_key=key, status="ready" if ex.text.strip() else "unreadable", page_count=len(ex.pages),
                   ocr_used=ex.ocr_used, warnings=ex.warnings, text=ex.text, pages=ex.pages)
    db.add(doc); db.commit()
    return _out(doc)


@router.get("", response_model=list[DocumentOut])
def list_documents(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Document).where(Document.user_id == user.id).order_by(Document.created_at.desc()))
    return [_out(d) for d in rows]


@router.get("/{doc_id}", response_model=DocumentDetail)
def get_document(doc_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _out(owned(db, user, doc_id), full=True)


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = owned(db, user, doc_id)
    LocalPrivateStorage().delete(d.storage_key)
    db.delete(d); db.commit()
