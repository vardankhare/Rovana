"""admin_user_suspension_phase4a

Revision ID: 4f8c2a9b1e30
Revises: 9c4a1d7e2f80
Create Date: 2026-11-26 13:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '4f8c2a9b1e30'
down_revision: Union[str, Sequence[str], None] = '9c4a1d7e2f80'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Additively introduce user account suspension & reactivation metadata on `users`."""
    op.add_column(
        'users',
        sa.Column('is_active', sa.Boolean(), server_default=sa.true(), nullable=False),
    )
    op.add_column(
        'users',
        sa.Column('suspended_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        'users',
        sa.Column('suspension_reason', sa.String(length=255), nullable=True),
    )
    op.add_column(
        'users',
        sa.Column('suspended_by_user_id', sa.String(length=64), nullable=True),
    )
    op.create_index('ix_users_is_active', 'users', ['is_active'], unique=False)


def downgrade() -> None:
    """Revert strictly the additive Phase 4A columns & index from `users`."""
    op.drop_index('ix_users_is_active', table_name='users')
    op.drop_column('users', 'suspended_by_user_id')
    op.drop_column('users', 'suspension_reason')
    op.drop_column('users', 'suspended_at')
    op.drop_column('users', 'is_active')
