"""add sla

Revision ID: 99cee0394239
Revises: 597837008807
Create Date: 2026-12-21 13:05:06.726201

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '99cee0394239'
down_revision: Union[str, Sequence[str], None] = '597837008807'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.alter_column('audit_logs', 'actor_id',
               existing_type=sa.INTEGER(),
               nullable=True)
    op.add_column('departments', sa.Column('sla_hours', sa.Integer(), server_default='72', nullable=False))
    op.add_column('requests', sa.Column('priority', sa.Enum('low', 'normal', 'high', name='priority', native_enum=False), server_default='normal', nullable=False))
    op.add_column('requests', sa.Column('sla_due_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('requests', sa.Column('escalated_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index('ix_requests_sla', 'requests', ['status', 'sla_due_at'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_index('ix_requests_sla', table_name='requests')
    op.drop_column('requests', 'escalated_at')
    op.drop_column('requests', 'sla_due_at')
    op.drop_column('requests', 'priority')
    op.drop_column('departments', 'sla_hours')
    op.alter_column('audit_logs', 'actor_id',
               existing_type=sa.INTEGER(),
               nullable=False)
