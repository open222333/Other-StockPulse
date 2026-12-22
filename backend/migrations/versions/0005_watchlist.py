"""watchlist_items：會員自選股

Revision ID: 0005
Revises: 0004
"""
import sqlalchemy as sa
from alembic import op

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'watchlist_items',
        sa.Column('user_id', sa.String(32), sa.ForeignKey('users.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('symbol', sa.String(10), sa.ForeignKey('stocks.symbol', ondelete='CASCADE', onupdate='CASCADE'),
                  primary_key=True),
        sa.Column('sort_order', sa.Integer, nullable=False, server_default='0'),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    # 依代號找追蹤者（通知用）
    op.create_index('ix_watchlist_items_symbol', 'watchlist_items', ['symbol'])


def downgrade() -> None:
    op.drop_table('watchlist_items')
