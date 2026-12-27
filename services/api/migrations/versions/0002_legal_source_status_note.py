"""Store legal source currency limitations."""
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade():
    op.execute("ALTER TABLE legal_sources ADD COLUMN status_note text")


def downgrade():
    op.execute("ALTER TABLE legal_sources DROP COLUMN status_note")
