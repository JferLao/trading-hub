"""add graph_status to documents

Revision ID: f3a9b2c1d4e5
Revises: 2799cc194579
Create Date: 2026-03-13 00:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = 'f3a9b2c1d4e5'
down_revision: Union[str, None] = '2799cc194579'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'documents',
        sa.Column(
            'graph_status',
            sa.String(length=20),
            server_default='pending',
            nullable=False,
            comment='图谱构建状态：pending / processing / done / failed',
        ),
    )


def downgrade() -> None:
    op.drop_column('documents', 'graph_status')
