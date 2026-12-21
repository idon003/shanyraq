"""add completed_at

Revision ID: f63ba9af2948
Revises: e666f503539a
Create Date: 2026-12-21 17:48:29.933348

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'f63ba9af2948'
down_revision: Union[str, Sequence[str], None] = 'e666f503539a'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('requests', sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True))
    # best guess for requests finished before this column existed
    op.execute("UPDATE requests SET completed_at = updated_at WHERE status = 'done'")


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('requests', 'completed_at')
