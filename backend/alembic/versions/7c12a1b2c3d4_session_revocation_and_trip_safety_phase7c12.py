"""session_revocation_and_trip_safety_phase7c12

Revision ID: 7c12a1b2c3d4
Revises: a1f3c5d7e901
Create Date: 2026-11-27 13:50:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "7c12a1b2c3d4"
down_revision: Union[str, Sequence[str], None] = "a1f3c5d7e901"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add JWT token_version column on users and create trip_safety_incidents table."""
    op.add_column(
        "users",
        sa.Column(
            "token_version",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("1"),
        ),
    )

    op.create_table(
        "trip_safety_incidents",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("trip_id", sa.String(length=64), nullable=False),
        sa.Column("booking_id", sa.String(length=64), nullable=True),
        sa.Column("reporter_user_id", sa.String(length=64), nullable=False),
        sa.Column("reporter_role", sa.String(length=24), nullable=False),
        sa.Column("incident_type", sa.String(length=32), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=True),
        sa.Column("longitude", sa.Float(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("acknowledged_by_user_id", sa.String(length=64), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_notes", sa.String(length=255), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "reporter_role IN ('passenger', 'driver', 'admin')",
            name="ck_trip_safety_reporter_role",
        ),
        sa.CheckConstraint(
            "incident_type IN ('sos_emergency', 'medical', 'vehicle_breakdown', 'safety_concern', 'route_deviation')",
            name="ck_trip_safety_incident_type",
        ),
        sa.CheckConstraint(
            "severity IN ('high', 'critical')",
            name="ck_trip_safety_severity",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved')",
            name="ck_trip_safety_status",
        ),
        sa.CheckConstraint(
            "latitude IS NULL OR (latitude >= -90.0 AND latitude <= 90.0)",
            name="ck_trip_safety_lat_range",
        ),
        sa.CheckConstraint(
            "longitude IS NULL OR (longitude >= -180.0 AND longitude <= 180.0)",
            name="ck_trip_safety_lng_range",
        ),
        sa.ForeignKeyConstraint(
            ["acknowledged_by_user_id"], ["users.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["booking_id"], ["trip_bookings.id"], ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["reporter_user_id"], ["users.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_trip_safety_incidents_trip_id",
        "trip_safety_incidents",
        ["trip_id"],
        unique=False,
    )
    op.create_index(
        "ix_trip_safety_incidents_reporter_user_id",
        "trip_safety_incidents",
        ["reporter_user_id"],
        unique=False,
    )
    op.create_index(
        "ix_trip_safety_trip_created",
        "trip_safety_incidents",
        ["trip_id", "created_at"],
        unique=False,
    )
    op.create_index(
        "ix_trip_safety_status_created",
        "trip_safety_incidents",
        ["status", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Drop Phase 7C-12 trip_safety_incidents table and users.token_version column."""
    op.drop_index("ix_trip_safety_status_created", table_name="trip_safety_incidents")
    op.drop_index("ix_trip_safety_trip_created", table_name="trip_safety_incidents")
    op.drop_index(
        "ix_trip_safety_incidents_reporter_user_id",
        table_name="trip_safety_incidents",
    )
    op.drop_index("ix_trip_safety_incidents_trip_id", table_name="trip_safety_incidents")
    op.drop_table("trip_safety_incidents")
    op.drop_column("users", "token_version")
