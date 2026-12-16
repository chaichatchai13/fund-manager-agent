"""Drop monitor watchlist, config, and activity log

Revision ID: 013_drop_monitor
Revises: 012_rule_scan_note
Create Date: 2026-09-07
"""
from alembic import op
import sqlalchemy as sa

revision = '013_drop_monitor'
down_revision = '012_rule_scan_note'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'monitor_watchlist',
        sa.Column('id', sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column('symbol', sa.String(20), nullable=False),
        sa.Column('added_at', sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index('ix_monitor_watchlist_symbol', 'monitor_watchlist', ['symbol'], unique=True)

    op.create_table(
        'monitor_config',
        sa.Column('id', sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.text('true')),
        sa.Column('drop_pct', sa.Float(), nullable=False, server_default='5.0'),
        sa.Column('otm_pct_min', sa.Float(), nullable=False, server_default='10.0'),
        sa.Column('otm_pct_max', sa.Float(), nullable=False, server_default='15.0'),
        sa.Column('dte_min_weeks', sa.Integer(), nullable=False, server_default='2'),
        sa.Column('dte_max_weeks', sa.Integer(), nullable=False, server_default='4'),
        sa.Column('mode', sa.String(20), nullable=False, server_default='paused'),
        sa.Column('interval_minutes', sa.Integer(), nullable=False, server_default='15'),
        sa.Column('bid_ask_fill_pct', sa.Float(), nullable=False, server_default='0.65'),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )

    op.create_table(
        'monitor_activity_log',
        sa.Column('id', sa.String(), primary_key=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('event_type', sa.String(40), nullable=False),
        sa.Column('symbol', sa.String(20), nullable=True),
        sa.Column('message', sa.String(500), nullable=False),
        sa.Column('details', sa.JSON(), nullable=True),
        sa.Column('rule_id', sa.String(), nullable=True),
    )
    op.create_index('ix_monitor_activity_log_created_at', 'monitor_activity_log', ['created_at'])
    op.create_index('ix_monitor_activity_log_event_type', 'monitor_activity_log', ['event_type'])
    op.create_index('ix_monitor_activity_log_symbol', 'monitor_activity_log', ['symbol'])

    # Seed default config row
    op.execute(
        "INSERT INTO monitor_config (enabled, drop_pct, otm_pct_min, otm_pct_max, "
        "dte_min_weeks, dte_max_weeks, mode, interval_minutes, bid_ask_fill_pct) "
        "VALUES (true, 5.0, 10.0, 15.0, 2, 4, 'paused', 15, 0.65)"
    )


def downgrade() -> None:
    op.drop_table('monitor_activity_log')
    op.drop_table('monitor_config')
    op.drop_table('monitor_watchlist')
