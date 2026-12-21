"""add invites and token version

Revision ID: f19c37e16037
Revises: 58f24bf830bc
Create Date: 2026-12-21 12:39:20.357764

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f19c37e16037'
down_revision: Union[str, Sequence[str], None] = '58f24bf830bc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('users', sa.Column('invite_token_hash', sa.String(length=64), nullable=True))
    op.add_column('users', sa.Column('invite_expires_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('users', sa.Column('token_version', sa.Integer(), server_default='0', nullable=False))
    op.alter_column('users', 'password_hash',
               existing_type=sa.VARCHAR(length=255),
               nullable=True)
    op.create_unique_constraint('users_invite_token_hash_key', 'users', ['invite_token_hash'])


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint('users_invite_token_hash_key', 'users', type_='unique')
    op.alter_column('users', 'password_hash',
               existing_type=sa.VARCHAR(length=255),
               nullable=False)
    op.drop_column('users', 'token_version')
    op.drop_column('users', 'invite_expires_at')
    op.drop_column('users', 'invite_token_hash')
