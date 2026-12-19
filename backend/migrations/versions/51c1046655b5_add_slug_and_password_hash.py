"""add slug and password hash

Revision ID: 51c1046655b5
Revises: c3fb5a5ff2d3
Create Date: 2026-12-19 20:30:13.989037

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '51c1046655b5'
down_revision: Union[str, Sequence[str], None] = 'c3fb5a5ff2d3'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('tenants', sa.Column('slug', sa.String(length=50), nullable=False))
    op.create_unique_constraint('tenants_slug_key', 'tenants', ['slug'])
    op.add_column('users', sa.Column('password_hash', sa.String(length=255), nullable=False))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column('users', 'password_hash')
    op.drop_constraint('tenants_slug_key', 'tenants', type_='unique')
    op.drop_column('tenants', 'slug')
