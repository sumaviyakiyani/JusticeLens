from datetime import date
import re
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session
from ..models import Judgment, JudgmentChunk, LegalChunk, LegalSource

JURISDICTION = "PK"  # only verified Pakistani packs exist; every query is filtered by jurisdiction
CONTRACT_LEGAL_MIN_SCORE = 0.72


def judgment_filters(db: Session) -> dict:
    authorized = (
        Judgment.jurisdiction == JURISDICTION,
        Judgment.reuse_authorized.is_(True),
    )
    courts = db.scalars(
        select(func.trim(Judgment.court))
        .where(*authorized, func.trim(Judgment.court) != "")
        .distinct()
        .order_by(func.trim(Judgment.court))
    ).all()
    earliest, latest = db.execute(
        select(func.min(Judgment.decided_on), func.max(Judgment.decided_on)).where(*authorized)
    ).one()
    return {
        "courts": courts,
        "date_range": {
            "earliest": earliest.isoformat() if earliest else None,
            "latest": latest.isoformat() if latest else None,
        },
    }


def status(db: Session, jurisdiction: str = JURISDICTION) -> dict:
    sources = select(func.count()).select_from(LegalSource).where(LegalSource.jurisdiction == jurisdiction)
    chunks = select(func.count()).select_from(LegalChunk).where(LegalChunk.jurisdiction == jurisdiction)
    judgments = select(func.count()).select_from(Judgment).where(
        Judgment.jurisdiction == jurisdiction, Judgment.reuse_authorized.is_(True)
    )
    unverified_judgments = select(func.count()).select_from(Judgment).where(
        Judgment.jurisdiction == jurisdiction, Judgment.reuse_authorized.is_(False)
    )
    judgment_chunks = select(func.count()).select_from(JudgmentChunk).join(
        Judgment, Judgment.id == JudgmentChunk.judgment_id
    ).where(Judgment.jurisdiction == jurisdiction, Judgment.reuse_authorized.is_(True))
    official = select(func.count()).select_from(LegalSource).where(
        LegalSource.jurisdiction == jurisdiction, LegalSource.verification_status == "official_host"
    )
    jurisdictions = sorted(
        set(db.scalars(select(LegalSource.jurisdiction).distinct()).all())
        | set(db.scalars(
            select(Judgment.jurisdiction).where(Judgment.reuse_authorized.is_(True)).distinct()
        ).all())
    )
    return {
        "jurisdiction": jurisdiction,
        "legal_sources": db.scalar(sources) or 0,
        "legal_chunks": db.scalar(chunks) or 0,
        "official_host_sources": db.scalar(official) or 0,
        "judgments": db.scalar(judgments) or 0,
        "unverified_judgments": db.scalar(unverified_judgments) or 0,
        "judgment_chunks": db.scalar(judgment_chunks) or 0,
        "available_jurisdictions": jurisdictions,
        "coverage_note": "Corpus counts show loaded material, not completeness or current legal validity.",
    }


def has_contract_legal_provisions(db: Session, jurisdiction: str = JURISDICTION) -> bool:
    return bool(db.scalar(
        select(func.count()).select_from(LegalSource).where(
            LegalSource.jurisdiction == jurisdiction,
            LegalSource.provision.is_not(None),
            LegalSource.verification_status == "official_host",
        )
    ))


def search_legal(
    db: Session,
    embedder,
    query: str,
    k: int = 6,
    jurisdiction: str = JURISDICTION,
    provinces: list[str] | None = None,
) -> list[dict]:
    vec = embedder.embed([query[:2000]], "RETRIEVAL_QUERY")[0]
    dist = LegalChunk.embedding.cosine_distance(vec)
    criteria = [
        LegalChunk.jurisdiction == jurisdiction,
        LegalSource.jurisdiction == jurisdiction,
        LegalSource.verification_status == "official_host",
    ]
    if provinces is not None:
        criteria.append(or_(LegalSource.province.is_(None), LegalSource.province.in_(provinces)))
    rows = db.execute(select(LegalChunk, LegalSource, (1 - dist).label("score")).join(LegalSource, LegalSource.id == LegalChunk.source_id)
                      .where(*criteria).order_by(dist).limit(k)).all()
    return [{"source_id": str(s.id), "title": s.title, "provision": s.provision, "doc_type": s.doc_type, "source_url": s.source_url,
             "province": s.province,
             "verification_status": s.verification_status, "status_note": s.status_note,
             "publication_date": s.publication_date.isoformat() if s.publication_date else None,
             "effective_date": s.effective_date.isoformat() if s.effective_date else None,
             "amendment_status": s.amendment_status or "unverified",
             "last_checked": s.last_checked.isoformat() if s.last_checked else None,
             "passage": c.text, "score": round(float(sc), 4)} for c, s, sc in rows]


def search_rights_legal(
    db: Session,
    embedder,
    query: str,
    selected_jurisdiction: str,
    k: int = 6,
) -> list[dict]:
    provinces = [] if selected_jurisdiction == "ICT" else [selected_jurisdiction]
    return search_legal(db, embedder, query, k=k, provinces=provinces)


def _contains_provision(provision: str, passage: str) -> bool:
    match = re.search(r"\d+[A-Za-z]?", provision)
    if not match:
        return False
    number = re.escape(match.group())
    return bool(re.search(rf"(?<!\d){number}\s*(?:[.)]|[-\u2013\u2014])", passage))


def search_contract_legal_candidates(db: Session, embedder, query: str, jurisdiction: str = JURISDICTION) -> list[dict]:
    """Return only high-similarity passages with an explicit, matching provision label."""
    candidates = search_legal(db, embedder, query, k=24, jurisdiction=jurisdiction)
    unique: dict[tuple[str, str], dict] = {}
    for candidate in candidates:
        provision = candidate["provision"]
        if not provision or candidate["score"] < CONTRACT_LEGAL_MIN_SCORE:
            continue
        if not _contains_provision(provision, candidate["passage"]):
            continue
        key = (candidate["source_url"].rstrip("/").casefold(), provision.casefold())
        previous = unique.get(key)
        if previous is None or candidate["score"] > previous["score"]:
            unique[key] = candidate
    return list(unique.values())


def search_judgments(
    db: Session,
    embedder,
    query: str,
    limit: int = 8,
    court: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict]:
    vec = embedder.embed([query[:2000]], "RETRIEVAL_QUERY")[0]
    dist = JudgmentChunk.embedding.cosine_distance(vec)
    criteria = [
        JudgmentChunk.jurisdiction == JURISDICTION,
        Judgment.jurisdiction == JURISDICTION,
        Judgment.reuse_authorized.is_(True),
    ]
    if court:
        criteria.append(func.lower(func.trim(Judgment.court)) == court.strip().lower())
    if date_from:
        criteria.append(Judgment.decided_on >= date_from)
    if date_to:
        criteria.append(Judgment.decided_on <= date_to)
    rows = db.execute(
        select(JudgmentChunk, Judgment, (1 - dist).label("score"))
        .join(Judgment, Judgment.id == JudgmentChunk.judgment_id)
        .where(*criteria)
        .order_by(dist)
        .limit(limit * 4)
    ).all()
    grouped: dict[str, dict] = {}
    for c, j, sc in rows:
        g = grouped.setdefault(str(j.id), {"judgment_id": str(j.id), "court": j.court, "title": j.title, "citation": j.citation,
                                          "decided_on": j.decided_on.isoformat() if j.decided_on else None, "source_url": j.source_url,
                                          "score": round(float(sc), 4), "passages": []})
        if len(g["passages"]) < 3:
            g["passages"].append({"text": c.text, "score": round(float(sc), 4)})
    return list(grouped.values())[:limit]
