"""
Market data layer: reshape instruments/datasets, add candle storage tables,
backtest_runs.config_identity, and (on PostgreSQL) the TimescaleDB hypertable.

Revision ID: 007_market_data
Revises: 006_backtest_orchestration
Create Date: 2026-12-15
"""
from alembic import op
import sqlalchemy as sa

revision = '007_market_data'
down_revision = '006_backtest_orchestration'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # --- instruments: new shape (batch mode so SQLite can alter too) ---
    with op.batch_alter_table('instruments') as batch:
        batch.add_column(sa.Column('segment', sa.String(length=20), nullable=False, server_default='EQ'))
        batch.add_column(sa.Column('isin', sa.String(length=20), nullable=True))
        batch.add_column(sa.Column('underlying_symbol', sa.String(length=50), nullable=True))
        batch.add_column(sa.Column('expiry', sa.Date(), nullable=True))
        batch.add_column(sa.Column('strike', sa.Float(), nullable=True))
        batch.add_column(sa.Column('option_type', sa.String(length=2), nullable=True))
        batch.add_column(sa.Column('is_active', sa.Boolean(), nullable=False, server_default=sa.true()))
        batch.add_column(sa.Column('provider_tokens', sa.JSON(), nullable=True))
        batch.add_column(sa.Column('updated_at', sa.DateTime(), nullable=True))
    op.execute("UPDATE instruments SET segment = 'INDEX' WHERE asset_type = 'INDEX'")
    op.execute("UPDATE instruments SET exchange = 'NSE' WHERE exchange IS NULL")
    with op.batch_alter_table('instruments') as batch:
        batch.drop_index('ix_instruments_symbol')
        batch.drop_column('asset_type')
        batch.alter_column('exchange', existing_type=sa.String(length=20), nullable=False, server_default='NSE')
        batch.create_index('ix_instruments_symbol', ['symbol'], unique=False)
        batch.create_index('ix_instruments_underlying_symbol', ['underlying_symbol'], unique=False)
        batch.create_unique_constraint(
            'uq_instrument_contract', ['exchange', 'symbol', 'expiry', 'strike', 'option_type']
        )

    op.create_table(
        'instrument_aliases',
        sa.Column('alias', sa.String(length=100), primary_key=True),
        sa.Column('instrument_id', sa.String(length=36), sa.ForeignKey('instruments.id', ondelete='CASCADE'), nullable=False),
    )
    op.create_index('ix_instrument_aliases_instrument_id', 'instrument_aliases', ['instrument_id'])

    op.create_table(
        'candles',
        sa.Column('instrument_id', sa.String(length=36), sa.ForeignKey('instruments.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('timeframe', sa.String(length=10), primary_key=True),
        sa.Column('ts', sa.DateTime(), primary_key=True),
        sa.Column('open', sa.Float(), nullable=False),
        sa.Column('high', sa.Float(), nullable=False),
        sa.Column('low', sa.Float(), nullable=False),
        sa.Column('close', sa.Float(), nullable=False),
        sa.Column('volume', sa.Float(), nullable=False, server_default='0'),
        sa.Column('oi', sa.Float(), nullable=True),
        sa.Column('source', sa.String(length=30), nullable=False),
        sa.Column('ingested_at', sa.DateTime(), nullable=True),
    )

    op.create_table(
        'candle_series',
        sa.Column('instrument_id', sa.String(length=36), sa.ForeignKey('instruments.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('timeframe', sa.String(length=10), primary_key=True),
        sa.Column('source', sa.String(length=30), nullable=False),
        sa.Column('is_adjusted', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('first_ts', sa.DateTime(), nullable=True),
        sa.Column('last_ts', sa.DateTime(), nullable=True),
        sa.Column('row_count', sa.Integer(), nullable=True),
        sa.Column('updated_at', sa.DateTime(), nullable=True),
    )

    op.create_table(
        'trading_holidays',
        sa.Column('exchange', sa.String(length=20), primary_key=True),
        sa.Column('date', sa.Date(), primary_key=True),
        sa.Column('description', sa.String(length=255), nullable=True),
    )

    op.create_table(
        'corporate_actions',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('instrument_id', sa.String(length=36), sa.ForeignKey('instruments.id', ondelete='CASCADE'), nullable=False),
        sa.Column('ex_date', sa.Date(), nullable=False),
        sa.Column('action_type', sa.String(length=10), nullable=False),
        sa.Column('ratio_from', sa.Float(), nullable=False),
        sa.Column('ratio_to', sa.Float(), nullable=False),
        sa.Column('price_factor', sa.Float(), nullable=False),
        sa.Column('raw_purpose', sa.Text(), nullable=True),
        sa.UniqueConstraint('instrument_id', 'ex_date', 'action_type', name='uq_corporate_action'),
    )
    op.create_index('ix_corporate_actions_instrument_id', 'corporate_actions', ['instrument_id'])

    op.create_table(
        'ingestion_runs',
        sa.Column('id', sa.String(length=36), primary_key=True),
        sa.Column('provider', sa.String(length=30), nullable=False),
        sa.Column('data_type', sa.String(length=30), nullable=False),
        sa.Column('symbols', sa.JSON(), nullable=True),
        sa.Column('range_start', sa.DateTime(), nullable=True),
        sa.Column('range_end', sa.DateTime(), nullable=True),
        sa.Column('rows_written', sa.Integer(), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False, server_default='RUNNING'),
        sa.Column('error_message', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=True),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
    )

    # --- datasets: market-data columns, file_path nullable ---
    with op.batch_alter_table('datasets') as batch:
        batch.alter_column('file_path', existing_type=sa.String(length=512), nullable=True)
        batch.add_column(sa.Column('instrument_id', sa.String(length=36), nullable=True))
        batch.add_column(sa.Column('source', sa.String(length=30), nullable=True))
        batch.add_column(sa.Column('is_adjusted', sa.Boolean(), nullable=True))
        batch.add_column(sa.Column('range_start', sa.DateTime(), nullable=True))
        batch.add_column(sa.Column('range_end', sa.DateTime(), nullable=True))
        batch.add_column(sa.Column('content_hash', sa.String(length=64), nullable=True))
        batch.create_foreign_key('fk_datasets_instrument_id', 'instruments', ['instrument_id'], ['id'])

    # --- backtest_runs.config_identity ---
    with op.batch_alter_table('backtest_runs') as batch:
        batch.add_column(sa.Column('config_identity', sa.String(length=64), nullable=True))
        batch.create_index('ix_backtest_runs_config_identity', ['config_identity'])

    # --- TimescaleDB (PostgreSQL only; mirrors app.db.timescale.ensure_timescale) ---
    if op.get_bind().dialect.name == 'postgresql':
        op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb")
        op.execute("SELECT create_hypertable('candles','ts', if_not_exists => TRUE, migrate_data => TRUE)")


def downgrade() -> None:
    with op.batch_alter_table('backtest_runs') as batch:
        batch.drop_index('ix_backtest_runs_config_identity')
        batch.drop_column('config_identity')

    with op.batch_alter_table('datasets') as batch:
        batch.drop_constraint('fk_datasets_instrument_id', type_='foreignkey')
        for col in ('content_hash', 'range_end', 'range_start', 'is_adjusted', 'source', 'instrument_id'):
            batch.drop_column(col)
        batch.alter_column('file_path', existing_type=sa.String(length=512), nullable=False)

    op.drop_table('ingestion_runs')
    op.drop_index('ix_corporate_actions_instrument_id', table_name='corporate_actions')
    op.drop_table('corporate_actions')
    op.drop_table('trading_holidays')
    op.drop_table('candle_series')
    op.drop_table('candles')
    op.drop_index('ix_instrument_aliases_instrument_id', table_name='instrument_aliases')
    op.drop_table('instrument_aliases')

    with op.batch_alter_table('instruments') as batch:
        batch.drop_constraint('uq_instrument_contract', type_='unique')
        batch.drop_index('ix_instruments_underlying_symbol')
        batch.drop_index('ix_instruments_symbol')
        batch.add_column(sa.Column('asset_type', sa.String(length=50), nullable=True))
    op.execute("UPDATE instruments SET asset_type = CASE WHEN segment = 'INDEX' THEN 'INDEX' ELSE 'EQUITY' END")
    with op.batch_alter_table('instruments') as batch:
        for col in ('updated_at', 'provider_tokens', 'is_active', 'option_type', 'strike',
                    'expiry', 'underlying_symbol', 'isin', 'segment'):
            batch.drop_column(col)
        batch.create_index('ix_instruments_symbol', ['symbol'], unique=True)
