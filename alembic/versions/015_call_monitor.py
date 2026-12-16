"""Covered-call jump monitor, rule source, activity log monitor column, monitor exit settings

Revision ID: 015_call_monitor
Revises: 014_fast_scan_interval
Create Date: 2026-12-16
"""
from alembic import op
import sqlalchemy as sa

revision = '015_call_monitor'
down_revision = '014_fast_scan_interval'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('sell_put_rules') as batch_op:
        batch_op.add_column(sa.Column('source', sa.String(20), nullable=False, server_default='manual'))
        batch_op.create_index('ix_sell_put_rules_source', ['source'])
    # Existing drop-monitor rules were identified by name only
    op.execute("UPDATE sell_put_rules SET source = 'drop_monitor' WHERE name LIKE 'Drop Monitor — %'")
    # The UI now calls it the Put Monitor
    op.execute(
        "UPDATE sell_put_rules SET name = 'Put Monitor' || substr(name, length('Drop Monitor') + 1) "
        "WHERE source = 'drop_monitor' AND name LIKE 'Drop Monitor — %'"
    )

    with op.batch_alter_table('monitor_activity_log') as batch_op:
        batch_op.add_column(sa.Column('monitor', sa.String(10), nullable=False, server_default='drop'))
        batch_op.create_index('ix_monitor_activity_log_monitor', ['monitor'])

    # Exit settings (profit target / stop-loss / ITM handling) for put-monitor rules
    with op.batch_alter_table('monitor_config') as batch_op:
        batch_op.add_column(sa.Column('profit_target_pct', sa.Float(), nullable=False, server_default='0.75'))
        batch_op.add_column(sa.Column('stop_loss_pct', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('itm_action', sa.String(20), nullable=False, server_default='let_assign'))
        batch_op.add_column(sa.Column('roll_when_dte', sa.Integer(), nullable=False, server_default='7'))
        batch_op.add_column(sa.Column('roll_target_weeks', sa.Integer(), nullable=False, server_default='4'))

    op.create_table(
        'call_monitor_config',
        sa.Column('id', sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column('enabled', sa.Boolean(), nullable=False, server_default=sa.text('false')),
        sa.Column('jump_pct', sa.Float(), nullable=False, server_default='5.0'),
        sa.Column('otm_pct_min', sa.Float(), nullable=False, server_default='10.0'),
        sa.Column('otm_pct_max', sa.Float(), nullable=False, server_default='15.0'),
        sa.Column('dte_min_weeks', sa.Integer(), nullable=False, server_default='2'),
        sa.Column('dte_max_weeks', sa.Integer(), nullable=False, server_default='4'),
        sa.Column('allocation_pct', sa.Float(), nullable=False, server_default='50.0'),
        sa.Column('mode', sa.String(20), nullable=False, server_default='paused'),
        sa.Column('interval_minutes', sa.Integer(), nullable=False, server_default='15'),
        sa.Column('bid_ask_fill_pct', sa.Float(), nullable=False, server_default='0.65'),
        sa.Column('profit_target_pct', sa.Float(), nullable=False, server_default='0.75'),
        sa.Column('stop_loss_pct', sa.Float(), nullable=True),
        sa.Column('itm_action', sa.String(20), nullable=False, server_default='let_assign'),
        sa.Column('roll_when_dte', sa.Integer(), nullable=False, server_default='7'),
        sa.Column('roll_target_weeks', sa.Integer(), nullable=False, server_default='4'),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_table(
        'call_monitor_state',
        sa.Column('symbol', sa.String(20), primary_key=True),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('base_price', sa.Float(), nullable=False),
        sa.Column('triggers_today', sa.Integer(), nullable=False, server_default='0'),
    )


def downgrade() -> None:
    op.drop_table('call_monitor_state')
    op.drop_table('call_monitor_config')
    with op.batch_alter_table('monitor_config') as batch_op:
        for col in ('roll_target_weeks', 'roll_when_dte', 'itm_action', 'stop_loss_pct', 'profit_target_pct'):
            batch_op.drop_column(col)
    with op.batch_alter_table('monitor_activity_log') as batch_op:
        batch_op.drop_index('ix_monitor_activity_log_monitor')
        batch_op.drop_column('monitor')
    with op.batch_alter_table('sell_put_rules') as batch_op:
        batch_op.drop_index('ix_sell_put_rules_source')
        batch_op.drop_column('source')
