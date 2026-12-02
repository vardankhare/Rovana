"""baseline_schema

Revision ID: 094e4fa57f7d
Revises:
Create Date: 2026-11-25 21:18:54.322390

Safe ORM Baseline Schema for Rovana Mobility matching backend/app/models.py.
Note: Live rovana.db pre-dates Alembic and is missing 2 ORM indexes
(ix_confirmed_trips_user_id, ix_passenger_requests_user_id); see DAY6_PHASE2A_REPORT.md
for non-destructive reconciliation before stamping live production/local DBs.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "094e4fa57f7d"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create initial baseline tables matching app.models."""
    op.create_table(
        "confirmed_trips",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column("request_id", sa.String(), nullable=False),
        sa.Column("match_id", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("cab_category", sa.String(), nullable=False),
        sa.Column("vehicle_model", sa.String(), nullable=False),
        sa.Column("vehicle_plate", sa.String(), nullable=False),
        sa.Column("driver_name", sa.String(), nullable=False),
        sa.Column("driver_avatar", sa.String(), nullable=True),
        sa.Column("driver_rating", sa.Float(), nullable=True),
        sa.Column("pickup_name", sa.String(), nullable=False),
        sa.Column("drop_name", sa.String(), nullable=False),
        sa.Column("pickup_time", sa.String(), nullable=False),
        sa.Column("dropoff_time", sa.String(), nullable=False),
        sa.Column("duration_min", sa.Integer(), nullable=True),
        sa.Column("distance_km", sa.Float(), nullable=True),
        sa.Column("user_solo_fare", sa.Integer(), nullable=False),
        sa.Column("user_pooled_fare", sa.Integer(), nullable=False),
        sa.Column("user_savings_amount", sa.Integer(), nullable=False),
        sa.Column("user_savings_pct", sa.Float(), nullable=False),
        sa.Column("total_pooled_fare", sa.Integer(), nullable=False),
        sa.Column("passengers_count", sa.Integer(), nullable=True),
        sa.Column("stops_json", sa.JSON(), nullable=True),
        sa.Column("co_passengers_json", sa.JSON(), nullable=True),
        sa.Column("cancellation_reason", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_confirmed_trips_id"), "confirmed_trips", ["id"], unique=False)
    op.create_index(op.f("ix_confirmed_trips_user_id"), "confirmed_trips", ["user_id"], unique=False)

    op.create_table(
        "email_verifications",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("code", sa.String(), nullable=False),
        sa.Column("verification_type", sa.String(), nullable=True),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=True),
        sa.Column("max_attempts", sa.Integer(), nullable=True),
        sa.Column("is_used", sa.Boolean(), nullable=True),
        sa.Column("delivery_status", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_email_verifications_email"), "email_verifications", ["email"], unique=False)
    op.create_index(op.f("ix_email_verifications_id"), "email_verifications", ["id"], unique=False)

    op.create_table(
        "passenger_requests",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("user_id", sa.String(), nullable=True),
        sa.Column("passenger_name", sa.String(), nullable=True),
        sa.Column("pickup_location_id", sa.String(), nullable=False),
        sa.Column("pickup_name", sa.String(), nullable=False),
        sa.Column("drop_location_id", sa.String(), nullable=False),
        sa.Column("drop_name", sa.String(), nullable=False),
        sa.Column("pickup_time", sa.String(), nullable=False),
        sa.Column("time_window_mins", sa.Integer(), nullable=True),
        sa.Column("passengers", sa.Integer(), nullable=True),
        sa.Column("max_detour_km", sa.Float(), nullable=True),
        sa.Column("luggage", sa.String(), nullable=True),
        sa.Column("accessibility_needed", sa.Boolean(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_passenger_requests_id"), "passenger_requests", ["id"], unique=False)
    op.create_index(op.f("ix_passenger_requests_user_id"), "passenger_requests", ["user_id"], unique=False)

    op.create_table(
        "simulation_snapshots",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=True),
        sa.Column("total_requests", sa.Integer(), nullable=True),
        sa.Column("matched_groups", sa.Integer(), nullable=True),
        sa.Column("match_success_rate", sa.Float(), nullable=True),
        sa.Column("total_savings_inr", sa.Integer(), nullable=True),
        sa.Column("avg_fare_reduction_pct", sa.Float(), nullable=True),
        sa.Column("avg_detour_km", sa.Float(), nullable=True),
        sa.Column("avg_waiting_time_mins", sa.Float(), nullable=True),
        sa.Column("vehicle_distance_reduced_km", sa.Float(), nullable=True),
        sa.Column("execution_time_ms", sa.Float(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_simulation_snapshots_id"), "simulation_snapshots", ["id"], unique=False)

    op.create_table(
        "users",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("full_name", sa.String(), nullable=False),
        sa.Column("phone", sa.String(), nullable=True),
        sa.Column("role", sa.String(), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_users_email"), "users", ["email"], unique=True)
    op.create_index(op.f("ix_users_id"), "users", ["id"], unique=False)


def downgrade() -> None:
    """Drop baseline tables."""
    op.drop_index(op.f("ix_users_id"), table_name="users")
    op.drop_index(op.f("ix_users_email"), table_name="users")
    op.drop_table("users")
    op.drop_index(op.f("ix_simulation_snapshots_id"), table_name="simulation_snapshots")
    op.drop_table("simulation_snapshots")
    op.drop_index(op.f("ix_passenger_requests_user_id"), table_name="passenger_requests")
    op.drop_index(op.f("ix_passenger_requests_id"), table_name="passenger_requests")
    op.drop_table("passenger_requests")
    op.drop_index(op.f("ix_email_verifications_id"), table_name="email_verifications")
    op.drop_index(op.f("ix_email_verifications_email"), table_name="email_verifications")
    op.drop_table("email_verifications")
    op.drop_index(op.f("ix_confirmed_trips_user_id"), table_name="confirmed_trips")
    op.drop_index(op.f("ix_confirmed_trips_id"), table_name="confirmed_trips")
    op.drop_table("confirmed_trips")
