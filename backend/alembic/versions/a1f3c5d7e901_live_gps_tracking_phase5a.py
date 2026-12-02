"""live_gps_tracking_phase5a

Revision ID: a1f3c5d7e901
Revises: 8d2b4e6f9a10
Create Date: 2026-11-26 14:40:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "a1f3c5d7e901"
down_revision: Union[str, Sequence[str], None] = "8d2b4e6f9a10"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create normalized `trip_tracking_sessions` and bounded `trip_location_points` tables."""
    op.create_table(
        "trip_tracking_sessions",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("trip_id", sa.String(length=64), nullable=False),
        sa.Column("driver_id", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("last_latitude", sa.Float(), nullable=True),
        sa.Column("last_longitude", sa.Float(), nullable=True),
        sa.Column("last_accuracy_m", sa.Float(), nullable=True),
        sa.Column("last_heading_deg", sa.Float(), nullable=True),
        sa.Column("last_speed_mps", sa.Float(), nullable=True),
        sa.Column("last_recorded_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("updates_count", sa.Integer(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("paused_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stopped_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("stop_reason", sa.String(length=120), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "status IN ('not_started', 'active', 'paused', 'stopped')",
            name="ck_tracking_session_status",
        ),
        sa.CheckConstraint(
            "last_latitude IS NULL OR (last_latitude >= -90.0 AND last_latitude <= 90.0)",
            name="ck_tracking_session_lat_range",
        ),
        sa.CheckConstraint(
            "last_longitude IS NULL OR (last_longitude >= -180.0 AND last_longitude <= 180.0)",
            name="ck_tracking_session_lng_range",
        ),
        sa.CheckConstraint(
            "last_accuracy_m IS NULL OR (last_accuracy_m >= 0.0 AND last_accuracy_m <= 5000.0)",
            name="ck_tracking_session_accuracy_range",
        ),
        sa.CheckConstraint(
            "last_heading_deg IS NULL OR (last_heading_deg >= 0.0 AND last_heading_deg <= 360.0)",
            name="ck_tracking_session_heading_range",
        ),
        sa.CheckConstraint(
            "last_speed_mps IS NULL OR (last_speed_mps >= 0.0 AND last_speed_mps <= 70.0)",
            name="ck_tracking_session_speed_range",
        ),
        sa.CheckConstraint(
            "updates_count >= 0",
            name="ck_tracking_session_updates_nonneg",
        ),
        sa.ForeignKeyConstraint(["driver_id"], ["drivers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("trip_id", name="uq_tracking_session_trip"),
    )
    op.create_index(
        "ix_tracking_session_driver_status",
        "trip_tracking_sessions",
        ["driver_id", "status"],
        unique=False,
    )
    op.create_index(
        "ix_trip_tracking_sessions_driver_id",
        "trip_tracking_sessions",
        ["driver_id"],
        unique=False,
    )
    op.create_index(
        "ix_trip_tracking_sessions_trip_id",
        "trip_tracking_sessions",
        ["trip_id"],
        unique=False,
    )

    op.create_table(
        "trip_location_points",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("session_id", sa.String(length=64), nullable=False),
        sa.Column("trip_id", sa.String(length=64), nullable=False),
        sa.Column("driver_id", sa.String(length=64), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("accuracy_m", sa.Float(), nullable=True),
        sa.Column("heading_deg", sa.Float(), nullable=True),
        sa.Column("speed_mps", sa.Float(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "latitude >= -90.0 AND latitude <= 90.0",
            name="ck_trip_loc_points_lat_range",
        ),
        sa.CheckConstraint(
            "longitude >= -180.0 AND longitude <= 180.0",
            name="ck_trip_loc_points_lng_range",
        ),
        sa.CheckConstraint(
            "accuracy_m IS NULL OR (accuracy_m >= 0.0 AND accuracy_m <= 5000.0)",
            name="ck_trip_loc_points_accuracy_range",
        ),
        sa.CheckConstraint(
            "heading_deg IS NULL OR (heading_deg >= 0.0 AND heading_deg <= 360.0)",
            name="ck_trip_loc_points_heading_range",
        ),
        sa.CheckConstraint(
            "speed_mps IS NULL OR (speed_mps >= 0.0 AND speed_mps <= 70.0)",
            name="ck_trip_loc_points_speed_range",
        ),
        sa.ForeignKeyConstraint(["driver_id"], ["drivers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(
            ["session_id"], ["trip_tracking_sessions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_trip_loc_points_trip_recorded",
        "trip_location_points",
        ["trip_id", "recorded_at"],
        unique=False,
    )
    op.create_index(
        "ix_trip_location_points_driver_id",
        "trip_location_points",
        ["driver_id"],
        unique=False,
    )
    op.create_index(
        "ix_trip_location_points_session_id",
        "trip_location_points",
        ["session_id"],
        unique=False,
    )
    op.create_index(
        "ix_trip_location_points_trip_id",
        "trip_location_points",
        ["trip_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop Phase 5A live tracking tables and indexes cleanly without modifying legacy tables."""
    op.drop_index("ix_trip_location_points_trip_id", table_name="trip_location_points")
    op.drop_index("ix_trip_location_points_session_id", table_name="trip_location_points")
    op.drop_index("ix_trip_location_points_driver_id", table_name="trip_location_points")
    op.drop_index("ix_trip_loc_points_trip_recorded", table_name="trip_location_points")
    op.drop_table("trip_location_points")

    op.drop_index("ix_trip_tracking_sessions_trip_id", table_name="trip_tracking_sessions")
    op.drop_index("ix_trip_tracking_sessions_driver_id", table_name="trip_tracking_sessions")
    op.drop_index("ix_tracking_session_driver_status", table_name="trip_tracking_sessions")
    op.drop_table("trip_tracking_sessions")
