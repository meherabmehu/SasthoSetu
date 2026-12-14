"""Store documentation drafts separately from published content."""

import sqlalchemy as sa
from alembic import op

revision = "20261214_0013"
down_revision = "20261120_0012"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("docs_publications", sa.Column("draft_content_json", sa.Text(), nullable=True))


def downgrade():
    op.drop_column("docs_publications", "draft_content_json")
