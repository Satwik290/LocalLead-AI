"""Public places from OpenStreetMap, shared by every workspace and read-only to the app."""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.create_table(
        "places",
        sa.Column("osm_id", sa.Text(), primary_key=True),
        sa.Column("country", sa.String(2), nullable=False),
        sa.Column("city", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("website", sa.Text(), nullable=False),
        sa.Column("phone", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("address", sa.Text(), nullable=False),
    )
    op.create_index("ix_places_country_city_category", "places", ["country", "city", "category"])
    op.execute("GRANT SELECT ON places TO ll_app")


def downgrade() -> None:
    op.drop_table("places")
