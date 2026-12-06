"""Rent and buy listings, price changes, sweeps, watches and alerts."""
from alembic import op
from app.homes.models import TABLES

revision = "0003_home_listings"
down_revision = "0002_stay_tracking"
branch_labels = None
depends_on = None


def upgrade():
    for t in TABLES:
        t.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    for t in reversed(TABLES):
        t.drop(bind=op.get_bind(), checkfirst=True)
