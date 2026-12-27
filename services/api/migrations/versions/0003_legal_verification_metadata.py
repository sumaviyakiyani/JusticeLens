"""Track legal publication currency and judgment reuse authorization."""
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade():
    op.execute("ALTER TABLE legal_sources ADD COLUMN publication_date date")
    op.execute("ALTER TABLE legal_sources ADD COLUMN amendment_status varchar(40)")
    op.execute("ALTER TABLE judgments ADD COLUMN reuse_authorized boolean NOT NULL DEFAULT false")
    op.execute("ALTER TABLE judgments ADD COLUMN reuse_note text")


def downgrade():
    op.execute("ALTER TABLE judgments DROP COLUMN reuse_note")
    op.execute("ALTER TABLE judgments DROP COLUMN reuse_authorized")
    op.execute("ALTER TABLE legal_sources DROP COLUMN amendment_status")
    op.execute("ALTER TABLE legal_sources DROP COLUMN publication_date")
