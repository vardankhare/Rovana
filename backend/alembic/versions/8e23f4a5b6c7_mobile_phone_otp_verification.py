"""mobile_phone_otp_verification

Revision ID: 8e23f4a5b6c7
Revises: 7c12a1b2c3d4
Create Date: 2026-11-27 19:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "8e23f4a5b6c7"
down_revision: Union[str, Sequence[str], None] = "7c12a1b2c3d4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Support mobile number registration, unique verified phones, and SMS OTP storage."""
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.alter_column(
            "email",
            existing_type=sa.String(),
            nullable=True,
        )
        batch_op.alter_column(
            "phone",
            existing_type=sa.String(),
            type_=sa.String(length=24),
            nullable=True,
        )
        batch_op.add_column(
            sa.Column(
                "phone_verified",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false(),
            )
        )
        batch_op.add_column(
            sa.Column(
                "phone_verified_at",
                sa.DateTime(timezone=True),
                nullable=True,
            )
        )
        batch_op.create_index("ix_users_phone", ["phone"], unique=False)

    op.create_index(
        "uq_users_verified_phone",
        "users",
        ["phone"],
        unique=True,
        sqlite_where=sa.text("phone IS NOT NULL AND phone_verified = 1"),
        postgresql_where=sa.text("phone IS NOT NULL AND phone_verified IS TRUE"),
    )

    op.create_table(
        "phone_verifications",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("phone_e164", sa.String(length=24), nullable=False),
        sa.Column("code", sa.String(length=128), nullable=False),
        sa.Column("verification_type", sa.String(length=16), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("max_attempts", sa.Integer(), nullable=False),
        sa.Column("is_used", sa.Boolean(), nullable=False),
        sa.Column("delivery_status", sa.String(length=32), nullable=False),
        sa.Column("provider", sa.String(length=32), nullable=False),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_phone_verifications_id",
        "phone_verifications",
        ["id"],
        unique=False,
    )
    op.create_index(
        "ix_phone_verifications_phone_e164",
        "phone_verifications",
        ["phone_e164"],
        unique=False,
    )
    op.create_index(
        "ix_phone_verifications_created_at",
        "phone_verifications",
        ["created_at"],
        unique=False,
    )
    op.create_index(
        "ix_phone_verifications_phone_created",
        "phone_verifications",
        ["phone_e164", "created_at"],
        unique=False,
    )


def downgrade() -> None:
    """Revert mobile OTP table and verified phone user columns."""
    op.drop_index("ix_phone_verifications_phone_created", table_name="phone_verifications")
    op.drop_index("ix_phone_verifications_created_at", table_name="phone_verifications")
    op.drop_index("ix_phone_verifications_phone_e164", table_name="phone_verifications")
    op.drop_index("ix_phone_verifications_id", table_name="phone_verifications")
    op.drop_table("phone_verifications")

    op.drop_index("uq_users_verified_phone", table_name="users")

    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_index("ix_users_phone")
        batch_op.drop_column("phone_verified_at")
        batch_op.drop_column("phone_verified")
        batch_op.alter_column(
            "phone",
            existing_type=sa.String(length=24),
            type_=sa.String(),
            nullable=True,
        )
        batch_op.alter_column(
            "email",
            existing_type=sa.String(),
            nullable=False,
        )
