from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import current_user
from ..models import LegalSource, User
from ..services import retrieval

router = APIRouter(prefix="/api/legal", tags=["legal"])


@router.get("/status")
def corpus_status(jurisdiction: str = "PK", user: User = Depends(current_user), db: Session = Depends(get_db)):
    return retrieval.status(db, jurisdiction)


@router.get("/sources")
def sources(jurisdiction: str = "PK", user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(LegalSource).where(LegalSource.jurisdiction == jurisdiction).order_by(LegalSource.title).limit(500))
    return [{"id": str(s.id), "title": s.title, "provision": s.provision, "doc_type": s.doc_type, "province": s.province, "source_url": s.source_url,
             "verification_status": s.verification_status, "status_note": s.status_note,
             "publication_date": s.publication_date.isoformat() if s.publication_date else None,
             "effective_date": s.effective_date.isoformat() if s.effective_date else None,
             "amendment_status": s.amendment_status or "unverified",
             "last_checked": s.last_checked.isoformat() if s.last_checked else None} for s in rows]
