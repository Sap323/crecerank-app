"""Brand geo_playbook_state JSONB for active fortnight tracking."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "043_brand_geo_playbook_state"
down_revision = "042_scan_panel_cache"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("brands", sa.Column("geo_playbook_state", JSONB, nullable=True))


def downgrade():
    op.drop_column("brands", "geo_playbook_state")
