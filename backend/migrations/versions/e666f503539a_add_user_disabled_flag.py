"""add user disabled flag

Revision ID: e666f503539a
Revises: 99cee0394239
Create Date: 2026-12-21 17:40:49.627389

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e666f503539a'
down_revision: Union[str, Sequence[str], None] = '99cee0394239'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('users', sa.Column('is_disabled', sa.Boolean(), server_default='false', nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'is_disabled')
