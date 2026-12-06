"""Coordinates, photos, furnishing and nearest station for rent and buy listings."""
import sqlalchemy as sa
from alembic import op
from app.homes.models import DETAIL_COLUMNS, HomeListing

revision = "0004_home_details"
down_revision = "0003_home_listings"
branch_labels = None
depends_on = None


def upgrade():
    # 0001 builds tables from the current models, so on a fresh database these columns exist already
    have = {c["name"] for c in sa.inspect(op.get_bind()).get_columns("home_listings")}
    with op.batch_alter_table("home_listings") as batch:
        for name in DETAIL_COLUMNS:
            if name not in have:
                col = HomeListing.__table__.c[name]
                batch.add_column(sa.Column(name, col.type, nullable=True))


def downgrade():
    with op.batch_alter_table("home_listings") as batch:
        for name in reversed(DETAIL_COLUMNS):
            batch.drop_column(name)
