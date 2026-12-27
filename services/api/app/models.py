import uuid
from datetime import date, datetime
from pgvector.sqlalchemy import Vector
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .config import get_settings
from .db import Base

DIM = get_settings().embedding_dim
_id = lambda: mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
_now = lambda: mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(100))
    ai_consent: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = _now()


class Document(Base):
    __tablename__ = "documents"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(10))  # pdf | docx | png | jpg
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    storage_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))  # ready | unreadable
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    ocr_used: Mapped[bool] = mapped_column(Boolean, default=False)
    warnings: Mapped[list] = mapped_column(JSONB, default=list)
    text: Mapped[str] = mapped_column(Text, default="")
    pages: Mapped[list] = mapped_column(JSONB, default=list)  # [{page, text, ocr}]
    created_at: Mapped[datetime] = _now()


class Analysis(Base):
    __tablename__ = "analyses"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))  # contract | fraud | rights
    status: Mapped[str] = mapped_column(String(20))
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = _now()


class LegalSource(Base):
    __tablename__ = "legal_sources"
    id: Mapped[uuid.UUID] = _id()
    title: Mapped[str] = mapped_column(Text)
    jurisdiction: Mapped[str] = mapped_column(String(8), index=True)  # ISO code, e.g. PK
    province: Mapped[str | None] = mapped_column(String(60))
    doc_type: Mapped[str] = mapped_column(String(40))
    provision: Mapped[str | None] = mapped_column(String(120))
    publication_date: Mapped[date | None] = mapped_column(Date)
    effective_date: Mapped[date | None] = mapped_column(Date)
    amendment_status: Mapped[str | None] = mapped_column(String(40))
    source_url: Mapped[str] = mapped_column(Text)
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")
    status_note: Mapped[str | None] = mapped_column(Text)
    last_checked: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = _now()
    chunks = relationship("LegalChunk", cascade="all, delete-orphan")


class LegalChunk(Base):
    __tablename__ = "legal_chunks"
    id: Mapped[uuid.UUID] = _id()
    source_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("legal_sources.id", ondelete="CASCADE"), index=True)
    jurisdiction: Mapped[str] = mapped_column(String(8), index=True)
    text: Mapped[str] = mapped_column(Text)
    embedding = mapped_column(Vector(DIM))


class Judgment(Base):
    __tablename__ = "judgments"
    id: Mapped[uuid.UUID] = _id()
    jurisdiction: Mapped[str] = mapped_column(String(8), index=True)
    court: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text)
    decided_on: Mapped[date | None] = mapped_column(Date)
    citation: Mapped[str | None] = mapped_column(Text)
    source_url: Mapped[str] = mapped_column(Text)
    reuse_authorized: Mapped[bool] = mapped_column(Boolean, default=False)
    reuse_note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    chunks = relationship("JudgmentChunk", cascade="all, delete-orphan")


class JudgmentChunk(Base):
    __tablename__ = "judgment_chunks"
    id: Mapped[uuid.UUID] = _id()
    judgment_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("judgments.id", ondelete="CASCADE"), index=True)
    jurisdiction: Mapped[str] = mapped_column(String(8), index=True)
    text: Mapped[str] = mapped_column(Text)
    embedding = mapped_column(Vector(DIM))
