"""initial schema: users, documents, analyses, legal knowledge, judgments (pgvector)"""
from alembic import op
from app.config import get_settings

revision = "0001"
down_revision = None
DIM = get_settings().embedding_dim


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("""CREATE TABLE users (
        id uuid PRIMARY KEY, email varchar(320) NOT NULL UNIQUE, password_hash varchar(100) NOT NULL,
        ai_consent boolean NOT NULL DEFAULT false, created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("""CREATE TABLE documents (
        id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        filename varchar(255) NOT NULL, kind varchar(10) NOT NULL, size_bytes bigint NOT NULL,
        sha256 varchar(64) NOT NULL, storage_key varchar(64) NOT NULL, status varchar(20) NOT NULL,
        page_count integer NOT NULL DEFAULT 0, ocr_used boolean NOT NULL DEFAULT false,
        warnings jsonb NOT NULL DEFAULT '[]', text text NOT NULL DEFAULT '', pages jsonb NOT NULL DEFAULT '[]',
        created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX ix_documents_user_id ON documents(user_id)")
    op.execute("""CREATE TABLE analyses (
        id uuid PRIMARY KEY, user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        document_id uuid REFERENCES documents(id) ON DELETE CASCADE, kind varchar(20) NOT NULL,
        status varchar(20) NOT NULL, result jsonb NOT NULL DEFAULT '{}', created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX ix_analyses_user_id ON analyses(user_id)")
    op.execute("""CREATE TABLE legal_sources (
        id uuid PRIMARY KEY, title text NOT NULL, jurisdiction varchar(8) NOT NULL, province varchar(60),
        doc_type varchar(40) NOT NULL, provision varchar(120), effective_date date, source_url text NOT NULL,
        verification_status varchar(20) NOT NULL DEFAULT 'unverified', last_checked date,
        created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX ix_legal_sources_jurisdiction ON legal_sources(jurisdiction)")
    op.execute(f"""CREATE TABLE legal_chunks (
        id uuid PRIMARY KEY, source_id uuid NOT NULL REFERENCES legal_sources(id) ON DELETE CASCADE,
        jurisdiction varchar(8) NOT NULL, text text NOT NULL, embedding vector({DIM}))""")
    op.execute("CREATE INDEX ix_legal_chunks_source ON legal_chunks(source_id)")
    op.execute("CREATE INDEX ix_legal_chunks_jur ON legal_chunks(jurisdiction)")
    op.execute("CREATE INDEX ix_legal_chunks_emb ON legal_chunks USING hnsw (embedding vector_cosine_ops)")
    op.execute("""CREATE TABLE judgments (
        id uuid PRIMARY KEY, jurisdiction varchar(8) NOT NULL, court text NOT NULL, title text NOT NULL,
        decided_on date, citation text, source_url text NOT NULL, created_at timestamptz NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX ix_judgments_jurisdiction ON judgments(jurisdiction)")
    op.execute(f"""CREATE TABLE judgment_chunks (
        id uuid PRIMARY KEY, judgment_id uuid NOT NULL REFERENCES judgments(id) ON DELETE CASCADE,
        jurisdiction varchar(8) NOT NULL, text text NOT NULL, embedding vector({DIM}))""")
    op.execute("CREATE INDEX ix_judgment_chunks_j ON judgment_chunks(judgment_id)")
    op.execute("CREATE INDEX ix_judgment_chunks_jur ON judgment_chunks(jurisdiction)")
    op.execute("CREATE INDEX ix_judgment_chunks_emb ON judgment_chunks USING hnsw (embedding vector_cosine_ops)")


def downgrade():
    for t in ["judgment_chunks", "judgments", "legal_chunks", "legal_sources", "analyses", "documents", "users"]:
        op.execute(f"DROP TABLE IF EXISTS {t} CASCADE")
