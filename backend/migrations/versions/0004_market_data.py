"""台股資料：股票主檔、每日行情、公司行動、三大法人、公告、新聞；爬蟲排程（crawler_jobs、crawler_runs）

Revision ID: 0004
Revises: 0003
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None

PRICE = sa.Numeric(14, 4)
RATIO = sa.Numeric(18, 8)


def _ts(name: str, nullable: bool = True, default: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable,
                     server_default=sa.func.now() if default else None)


def _stock_fk() -> sa.Column:
    return sa.Column('symbol', sa.String(10), sa.ForeignKey('stocks.symbol', ondelete='CASCADE', onupdate='CASCADE'),
                     nullable=False)


def upgrade() -> None:
    op.create_table(
        'stocks',
        sa.Column('symbol', sa.String(10), primary_key=True),
        sa.Column('market', sa.String(8), nullable=False),
        sa.Column('name', sa.String(100), nullable=False, server_default=''),
        sa.Column('short_name', sa.String(50), nullable=False, server_default=''),
        sa.Column('kind', sa.String(8), nullable=False, server_default='stock'),
        sa.Column('industry_code', sa.String(8), nullable=True),
        sa.Column('industry', sa.String(50), nullable=True),
        sa.Column('listed_date', sa.Date, nullable=True),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.true()),
        _ts('created_at', False, True), _ts('updated_at', False, True),
        sa.CheckConstraint("kind IN ('stock', 'etf')", name='ck_stocks_kind'),
    )
    op.create_index('ix_stocks_market', 'stocks', ['market'])
    # 名稱模糊搜尋（pg_trgm 已於 0001 建立）
    op.execute('CREATE INDEX ix_stocks_name_trgm ON stocks USING gin ((name || \' \' || short_name) gin_trgm_ops)')

    op.create_table(
        'daily_prices',
        _stock_fk(),
        sa.Column('trade_date', sa.Date, nullable=False),
        sa.Column('market', sa.String(8), nullable=False),
        sa.Column('open', PRICE), sa.Column('high', PRICE), sa.Column('low', PRICE), sa.Column('close', PRICE),
        sa.Column('change', PRICE),
        sa.Column('volume', sa.BigInteger), sa.Column('turnover', sa.Numeric(20, 0)),
        sa.Column('transactions', sa.Integer),
        sa.PrimaryKeyConstraint('symbol', 'trade_date'),
    )
    op.create_index('ix_daily_prices_trade_date', 'daily_prices', ['trade_date'])

    op.create_table(
        'corporate_actions',
        sa.Column('id', sa.String(32), primary_key=True),
        _stock_fk(),
        sa.Column('market', sa.String(8), nullable=False),
        sa.Column('action_type', sa.String(24), nullable=False),
        sa.Column('ex_date', sa.Date, nullable=False),
        sa.Column('cash_dividend', RATIO), sa.Column('stock_dividend_ratio', RATIO), sa.Column('ratio', RATIO),
        sa.Column('payment_date', sa.Date), sa.Column('effective_date', sa.Date),
        sa.Column('source', sa.String(100), nullable=False),
        sa.Column('note', sa.String(200), nullable=False, server_default=''),
        _ts('updated_at', False, True),
        sa.UniqueConstraint('symbol', 'action_type', 'ex_date', name='uq_corporate_actions_event'),
        sa.CheckConstraint("action_type IN ('dividend', 'split', 'capital_reduction')",
                           name='ck_corporate_actions_type'),
    )
    op.create_index('ix_corporate_actions_symbol', 'corporate_actions', ['symbol'])
    op.create_index('ix_corporate_actions_ex_date', 'corporate_actions', ['ex_date'])

    op.create_table(
        'institutional_trades',
        _stock_fk(),
        sa.Column('trade_date', sa.Date, nullable=False),
        sa.Column('market', sa.String(8), nullable=False),
        sa.Column('foreign_net', sa.BigInteger, nullable=False),
        sa.Column('trust_net', sa.BigInteger, nullable=False),
        sa.Column('dealer_net', sa.BigInteger, nullable=False),
        sa.Column('total_net', sa.BigInteger, nullable=False),
        sa.PrimaryKeyConstraint('symbol', 'trade_date'),
    )
    op.create_index('ix_institutional_trades_trade_date', 'institutional_trades', ['trade_date'])

    op.create_table(
        'announcements',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('source', sa.String(100), nullable=False),
        sa.Column('external_id', sa.String(200), nullable=False),
        sa.Column('symbol', sa.String(10), nullable=True),
        sa.Column('company_name', sa.String(100), nullable=False, server_default=''),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('content', sa.Text, nullable=False, server_default=''),
        sa.Column('clause', sa.String(100), nullable=False, server_default=''),
        sa.Column('fact_date', sa.Date), sa.Column('url', sa.String(2000)),
        _ts('published_at', False), _ts('created_at', False, True),
        sa.UniqueConstraint('source', 'external_id', name='uq_announcements_external'),
    )
    op.create_index('ix_announcements_symbol', 'announcements', ['symbol'])
    op.create_index('ix_announcements_published_at', 'announcements', ['published_at'])

    op.create_table(
        'news_items',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('source', sa.String(100), nullable=False),
        sa.Column('url', sa.String(2000), nullable=False, unique=True),
        sa.Column('title', sa.String(500), nullable=False),
        sa.Column('summary', sa.String(1000), nullable=False, server_default=''),
        sa.Column('symbols', ARRAY(sa.String(10)), nullable=False, server_default='{}'),
        _ts('published_at', False), _ts('created_at', False, True),
    )
    op.create_index('ix_news_items_source', 'news_items', ['source'])
    op.create_index('ix_news_items_published_at', 'news_items', ['published_at'])
    op.execute('CREATE INDEX ix_news_items_symbols ON news_items USING gin (symbols)')

    op.create_table(
        'crawler_jobs',
        sa.Column('name', sa.String(50), primary_key=True),
        sa.Column('enabled', sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column('schedule', sa.String(100), nullable=False),
        sa.Column('config', JSONB, nullable=False, server_default='{}'),
        _ts('updated_at', False, True),
    )
    op.create_table(
        'crawler_runs',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('job', sa.String(50), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('trigger', sa.String(16), nullable=False),
        sa.Column('rows', sa.Integer, nullable=False, server_default='0'),
        sa.Column('message', sa.String(1000), nullable=False, server_default=''),
        _ts('started_at', False, True), _ts('finished_at'),
        sa.CheckConstraint("status IN ('running', 'success', 'failed', 'skipped')", name='ck_crawler_runs_status'),
    )
    op.create_index('ix_crawler_runs_job', 'crawler_runs', ['job', 'started_at'])


def downgrade() -> None:
    for t in ('crawler_runs', 'crawler_jobs', 'news_items', 'announcements', 'institutional_trades',
              'corporate_actions', 'daily_prices', 'stocks'):
        op.drop_table(t)
