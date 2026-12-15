"""
Baseline schema: every table that existed before revision 003.

There is no revision 002: the numbering skipped it (the old 003 pointed at a
non-existent '002_fixtures'). This revision fills that gap so a fresh database
can run `alembic upgrade head`. Tables are created in their pre-003 shape;
later columns are added by 003-006, and 007 reshapes instruments/datasets.

Revision ID: 001_baseline
Revises:
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa

revision = '001_baseline'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'users',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('email', sa.String(length=255), nullable=False),
        sa.Column('hashed_password', sa.String(length=255), nullable=False),
        sa.Column('full_name', sa.String(length=255), nullable=True),
        sa.Column('is_active', sa.Boolean(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_users_email', 'users', ['email'], unique=True)

    op.create_table(
        'strategies',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('description', sa.Text(), nullable=True),
        sa.Column('current_version', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    )

    op.create_table(
        'strategy_versions',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('strategy_id', sa.String(length=36), sa.ForeignKey('strategies.id'), nullable=False),
        sa.Column('version', sa.Integer(), nullable=False),
        sa.Column('dsl_json', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )

    # Old shape: symbol unique, asset_type column. Reshaped in 007.
    op.create_table(
        'instruments',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('symbol', sa.String(length=50), nullable=False),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('exchange', sa.String(length=20), nullable=True),
        sa.Column('asset_type', sa.String(length=50), nullable=True),
        sa.Column('lot_size', sa.Integer(), nullable=True),
        sa.Column('tick_size', sa.Float(), nullable=True),
    )
    op.create_index('ix_instruments_symbol', 'instruments', ['symbol'], unique=True)

    # Old shape: file_path NOT NULL, no market-data columns. Reshaped in 007.
    op.create_table(
        'datasets',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('name', sa.String(length=255), nullable=False),
        sa.Column('symbol', sa.String(length=50), nullable=False),
        sa.Column('timeframe', sa.String(length=20), nullable=False),
        sa.Column('file_path', sa.String(length=512), nullable=False),
        sa.Column('row_count', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
    )

    # Pre-005/006 shape: no cost_profile_version_id, no orchestration columns.
    op.create_table(
        'backtest_runs',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('user_id', sa.String(length=36), sa.ForeignKey('users.id'), nullable=False),
        sa.Column('strategy_version_id', sa.String(length=36), sa.ForeignKey('strategy_versions.id'), nullable=False),
        sa.Column('dataset_id', sa.String(length=36), sa.ForeignKey('datasets.id'), nullable=True),
        sa.Column('status', sa.String(length=50), nullable=True),
        sa.Column('initial_capital', sa.Float(), nullable=True),
        sa.Column('final_capital', sa.Float(), nullable=True),
        sa.Column('total_net_pnl', sa.Float(), nullable=True),
        sa.Column('total_trades', sa.Integer(), nullable=True),
        sa.Column('winning_trades', sa.Integer(), nullable=True),
        sa.Column('losing_trades', sa.Integer(), nullable=True),
        sa.Column('win_rate', sa.Float(), nullable=True),
        sa.Column('profit_factor', sa.Float(), nullable=True),
        sa.Column('sharpe_ratio', sa.Float(), nullable=True),
        sa.Column('max_drawdown_percent', sa.Float(), nullable=True),
        sa.Column('equity_curve_json', sa.JSON(), nullable=True),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=True),
        sa.Column('completed_at', sa.DateTime(), nullable=True),
    )
    op.create_index('ix_backtest_runs_status', 'backtest_runs', ['status'])

    op.create_table(
        'trades',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('backtest_run_id', sa.String(length=36), sa.ForeignKey('backtest_runs.id'), nullable=False),
        sa.Column('trade_identifier', sa.String(length=50), nullable=False),
        sa.Column('symbol', sa.String(length=50), nullable=False),
        sa.Column('side', sa.String(length=20), nullable=False),
        sa.Column('entry_time', sa.String(length=50), nullable=False),
        sa.Column('entry_price', sa.Float(), nullable=False),
        sa.Column('exit_time', sa.String(length=50), nullable=True),
        sa.Column('exit_price', sa.Float(), nullable=True),
        sa.Column('quantity', sa.Float(), nullable=False),
        sa.Column('gross_pnl', sa.Float(), nullable=True),
        sa.Column('net_pnl', sa.Float(), nullable=True),
        sa.Column('total_costs', sa.Float(), nullable=True),
        sa.Column('exit_reason', sa.String(length=100), nullable=True),
        sa.Column('entry_indicators_json', sa.JSON(), nullable=True),
        sa.Column('exit_indicators_json', sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_table('trades')
    op.drop_index('ix_backtest_runs_status', table_name='backtest_runs')
    op.drop_table('backtest_runs')
    op.drop_table('datasets')
    op.drop_index('ix_instruments_symbol', table_name='instruments')
    op.drop_table('instruments')
    op.drop_table('strategy_versions')
    op.drop_table('strategies')
    op.drop_index('ix_users_email', table_name='users')
    op.drop_table('users')
