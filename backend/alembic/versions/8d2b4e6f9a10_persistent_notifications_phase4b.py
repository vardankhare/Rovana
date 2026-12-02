"""persistent_notifications_phase4b

Revision ID: 8d2b4e6f9a10
Revises: 4f8c2a9b1e30
Create Date: 2026-11-26 14:05:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '8d2b4e6f9a10'
down_revision: Union[str, Sequence[str], None] = '4f8c2a9b1e30'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create persistent normalized `notifications` table, checks, and indexes."""
    op.create_table(
        'notifications',
        sa.Column('id', sa.String(length=64), nullable=False),
        sa.Column('user_id', sa.String(length=64), nullable=False),
        sa.Column('category', sa.String(length=40), nullable=False),
        sa.Column('event_key', sa.String(length=64), nullable=False),
        sa.Column('dedupe_key', sa.String(length=120), nullable=True),
        sa.Column('title', sa.String(length=120), nullable=False),
        sa.Column('message', sa.String(length=400), nullable=False),
        sa.Column('related_entity_type', sa.String(length=32), nullable=True),
        sa.Column('related_entity_id', sa.String(length=64), nullable=True),
        sa.Column('metadata_json', sa.JSON(), nullable=True),
        sa.Column('is_read', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "category IN ('match', 'booking', 'trip', 'driver_fleet', 'admin_ops', 'account')",
            name='ck_notifications_category',
        ),
        sa.CheckConstraint(
            "related_entity_type IS NULL OR related_entity_type IN ('match_offer', 'booking', 'shared_trip', 'driver_trip', 'driver_profile', 'vehicle', 'ride_request', 'admin_fleet', 'account')",
            name='ck_notifications_entity_type',
        ),
        sa.CheckConstraint(
            'NOT is_read OR read_at IS NOT NULL',
            name='ck_notifications_read_timestamp',
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_notifications_user_id', 'notifications', ['user_id'], unique=False)
    op.create_index(
        'ix_notifications_user_read_created',
        'notifications',
        ['user_id', 'is_read', 'created_at'],
        unique=False,
    )
    op.create_index(
        'ix_notifications_user_archived_created',
        'notifications',
        ['user_id', 'archived_at', 'created_at'],
        unique=False,
    )
    op.create_index(
        'uq_notifications_user_dedupe',
        'notifications',
        ['user_id', 'dedupe_key'],
        unique=True,
        sqlite_where=sa.text('dedupe_key IS NOT NULL'),
        postgresql_where=sa.text('dedupe_key IS NOT NULL'),
    )


def downgrade() -> None:
    """Drop strictly the Phase 4B `notifications` table and its indexes."""
    op.drop_index('uq_notifications_user_dedupe', table_name='notifications')
    op.drop_index('ix_notifications_user_archived_created', table_name='notifications')
    op.drop_index('ix_notifications_user_read_created', table_name='notifications')
    op.drop_index('ix_notifications_user_id', table_name='notifications')
    op.drop_table('notifications')
