"""WhatsApp landlord inquiries and the facts read from replies."""
from alembic import op
from app.outreach.models import TABLES

revision = "0007_outreach"
down_revision = "0006_videos"
branch_labels = None
depends_on = None


def upgrade():
    for table in TABLES:
        table.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    for table in reversed(TABLES):
        table.drop(bind=op.get_bind(), checkfirst=True)
