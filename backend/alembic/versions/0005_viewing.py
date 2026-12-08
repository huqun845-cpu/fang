"""Advertiser phone numbers and saved listings for viewings."""
import sqlalchemy as sa
from alembic import op
from app.homes.models import HomeFavorite

revision = "0005_viewing"
down_revision = "0004_home_details"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    # 0001 builds tables from the current models, so on a fresh database these exist already
    if "phone" not in {c["name"] for c in sa.inspect(bind).get_columns("home_listings")}:
        with op.batch_alter_table("home_listings") as batch:
            batch.add_column(sa.Column("phone", sa.String(20), nullable=True))
    HomeFavorite.__table__.create(bind=bind, checkfirst=True)


def downgrade():
    HomeFavorite.__table__.drop(bind=op.get_bind(), checkfirst=True)
    with op.batch_alter_table("home_listings") as batch:
        batch.drop_column("phone")
