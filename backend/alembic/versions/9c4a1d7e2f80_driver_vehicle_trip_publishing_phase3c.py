"""driver_vehicle_trip_publishing_phase3c

Revision ID: 9c4a1d7e2f80
Revises: 68846ff7504b
Create Date: 2026-11-25 23:32:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9c4a1d7e2f80'
down_revision: Union[str, Sequence[str], None] = '68846ff7504b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Apply additive Phase 3C fleet onboarding, vehicle verification, and trip publishing columns."""
    with op.batch_alter_table('drivers', schema=None) as batch_op:
        batch_op.add_column(sa.Column('license_expiry', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('experience_years', sa.Integer(), server_default=sa.text('0'), nullable=False))
        batch_op.add_column(sa.Column('home_city', sa.String(length=80), server_default='Mumbai', nullable=False))
        batch_op.add_column(sa.Column('bio', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('review_notes', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('reviewed_by_user_id', sa.String(length=64), nullable=True))
        batch_op.create_check_constraint(
            'ck_drivers_experience_years',
            'experience_years >= 0 AND experience_years <= 80',
        )
        batch_op.create_foreign_key(
            'fk_drivers_reviewed_by_user_id',
            'users',
            ['reviewed_by_user_id'],
            ['id'],
            ondelete='SET NULL',
        )

    with op.batch_alter_table('vehicles', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('verification_status', sa.String(length=24), server_default='pending', nullable=False)
        )
        batch_op.add_column(sa.Column('verified_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('review_notes', sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column('reviewed_at', sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column('reviewed_by_user_id', sa.String(length=64), nullable=True))
        batch_op.create_check_constraint(
            'ck_vehicles_verification_status',
            "verification_status IN ('pending', 'verified', 'rejected')",
        )
        batch_op.create_index('ix_vehicles_verification_status', ['verification_status'], unique=False)
        batch_op.create_foreign_key(
            'fk_vehicles_reviewed_by_user_id',
            'users',
            ['reviewed_by_user_id'],
            ['id'],
            ondelete='SET NULL',
        )

    with op.batch_alter_table('trips', schema=None) as batch_op:
        batch_op.add_column(sa.Column('luggage_capacity_units', sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column('accessibility_available', sa.Boolean(), nullable=True))
        batch_op.add_column(sa.Column('driver_notes', sa.String(length=255), nullable=True))
        batch_op.create_check_constraint(
            'ck_trips_luggage_capacity_units',
            'luggage_capacity_units IS NULL OR (luggage_capacity_units >= 0 AND luggage_capacity_units <= 10)',
        )

    op.create_table(
        'fleet_approval_logs',
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('entity_type', sa.String(length=24), nullable=False),
        sa.Column('entity_id', sa.String(length=64), nullable=False),
        sa.Column('action', sa.String(length=32), nullable=False),
        sa.Column('previous_status', sa.String(length=64), nullable=True),
        sa.Column('new_status', sa.String(length=64), nullable=False),
        sa.Column('reason', sa.String(length=255), nullable=True),
        sa.Column('actor_user_id', sa.String(length=64), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("entity_type IN ('driver', 'vehicle')", name='ck_fleet_approval_logs_entity_type'),
        sa.CheckConstraint(
            "action IN ('submitted', 'updated', 'approved', 'rejected', 'suspended', 'reactivated', 'status_changed')",
            name='ck_fleet_approval_logs_action',
        ),
        sa.ForeignKeyConstraint(['actor_user_id'], ['users.id'], ondelete='RESTRICT'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('fleet_approval_logs', schema=None) as batch_op:
        batch_op.create_index('ix_fleet_approval_logs_actor_user_id', ['actor_user_id'], unique=False)
        batch_op.create_index('ix_fleet_approval_logs_entity_id', ['entity_id'], unique=False)
        batch_op.create_index(
            'ix_fleet_approval_logs_entity_created',
            ['entity_type', 'entity_id', 'created_at'],
            unique=False,
        )


def downgrade() -> None:
    """Revert strictly the additive Phase 3C schema changes."""
    with op.batch_alter_table('fleet_approval_logs', schema=None) as batch_op:
        batch_op.drop_index('ix_fleet_approval_logs_entity_created')
        batch_op.drop_index('ix_fleet_approval_logs_entity_id')
        batch_op.drop_index('ix_fleet_approval_logs_actor_user_id')
    op.drop_table('fleet_approval_logs')

    with op.batch_alter_table('trips', schema=None) as batch_op:
        batch_op.drop_constraint('ck_trips_luggage_capacity_units', type_='check')
        batch_op.drop_column('driver_notes')
        batch_op.drop_column('accessibility_available')
        batch_op.drop_column('luggage_capacity_units')

    with op.batch_alter_table('vehicles', schema=None) as batch_op:
        batch_op.drop_constraint('fk_vehicles_reviewed_by_user_id', type_='foreignkey')
        batch_op.drop_index('ix_vehicles_verification_status')
        batch_op.drop_constraint('ck_vehicles_verification_status', type_='check')
        batch_op.drop_column('reviewed_by_user_id')
        batch_op.drop_column('reviewed_at')
        batch_op.drop_column('review_notes')
        batch_op.drop_column('verified_at')
        batch_op.drop_column('verification_status')

    with op.batch_alter_table('drivers', schema=None) as batch_op:
        batch_op.drop_constraint('fk_drivers_reviewed_by_user_id', type_='foreignkey')
        batch_op.drop_constraint('ck_drivers_experience_years', type_='check')
        batch_op.drop_column('reviewed_by_user_id')
        batch_op.drop_column('reviewed_at')
        batch_op.drop_column('review_notes')
        batch_op.drop_column('bio')
        batch_op.drop_column('home_city')
        batch_op.drop_column('experience_years')
        batch_op.drop_column('license_expiry')
