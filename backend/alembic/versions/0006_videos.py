"""Videos and 360° tours found on listing pages."""
import sqlalchemy as sa
from alembic import op

revision = "0006_videos"
down_revision = "0005_viewing"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    if "videos" not in {c["name"] for c in sa.inspect(bind).get_columns("home_listings")}:
        with op.batch_alter_table("home_listings") as batch:
            batch.add_column(sa.Column("videos", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("home_listings") as batch:
        batch.drop_column("videos")
