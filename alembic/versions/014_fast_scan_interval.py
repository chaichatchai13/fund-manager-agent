"""Configurable drop-monitor fast-scan interval

Revision ID: 014_fast_scan_interval
Revises: 013_drop_monitor
Create Date: 2026-12-16
"""
from alembic import op
import sqlalchemy as sa

revision = '014_fast_scan_interval'
down_revision = '013_drop_monitor'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('monitor_config') as batch_op:
        batch_op.add_column(
            sa.Column('fast_scan_interval_minutes', sa.Integer(), nullable=False, server_default='1')
        )


def downgrade() -> None:
    with op.batch_alter_table('monitor_config') as batch_op:
        batch_op.drop_column('fast_scan_interval_minutes')
