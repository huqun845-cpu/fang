"""Price history, watches and alerts for short stays."""
from alembic import op
from app.stays.tracking_models import StayAlert, StayListingRecord, StaySnapshot, StayWatch

revision = "0002_stay_tracking"
down_revision = "0001_initial"
branch_labels = None
depends_on = None
TABLES = [StayListingRecord.__table__, StaySnapshot.__table__, StayWatch.__table__, StayAlert.__table__]


def upgrade():
    # 0001 creates every table it knows about, so on a fresh database these may already exist
    for t in TABLES:
        t.create(bind=op.get_bind(), checkfirst=True)


def downgrade():
    for t in reversed(TABLES):
        t.drop(bind=op.get_bind(), checkfirst=True)
