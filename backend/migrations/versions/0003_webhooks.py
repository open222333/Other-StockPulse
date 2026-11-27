"""webhooks：會員推送（webhooks、webhook_deliveries）與外部推送（inbound_sources、inbound_events）

Revision ID: 0003
Revises: 0002
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = '0003'
down_revision = '0002'
branch_labels = None
depends_on = None


def _ts(name: str, nullable: bool = True, default: bool = False) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable,
                     server_default=sa.func.now() if default else None)


def upgrade() -> None:
    op.create_table(
        'webhooks',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('user_id', sa.String(32), sa.ForeignKey('users.id', ondelete='CASCADE'), nullable=False),
        sa.Column('name', sa.String(100), nullable=False, server_default=''),
        sa.Column('url', sa.String(2000), nullable=False),
        sa.Column('secret', sa.String(100), nullable=False),
        sa.Column('events', ARRAY(sa.String(50)), nullable=False, server_default='{}'),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column('disabled_reason', sa.String(200), nullable=True),
        sa.Column('consecutive_failures', sa.Integer, nullable=False, server_default='0'),
        _ts('last_success_at'), _ts('last_failure_at'), _ts('created_at', False, True),
    )
    op.create_index('ix_webhooks_user_id', 'webhooks', ['user_id'])

    op.create_table(
        'webhook_deliveries',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('webhook_id', sa.String(32), sa.ForeignKey('webhooks.id', ondelete='CASCADE'), nullable=False),
        sa.Column('event', sa.String(50), nullable=False),
        sa.Column('payload', JSONB, nullable=False),
        sa.Column('status', sa.String(16), nullable=False, server_default='pending'),
        sa.Column('attempts', sa.Integer, nullable=False, server_default='0'),
        _ts('next_attempt_at', False, True),
        sa.Column('response_status', sa.Integer, nullable=True),
        sa.Column('error', sa.String(500), nullable=True),
        sa.Column('duration_ms', sa.Integer, nullable=True),
        _ts('created_at', False, True), _ts('delivered_at'),
        sa.CheckConstraint("status IN ('pending', 'success', 'failed')", name='ck_webhook_deliveries_status'),
    )
    op.create_index('ix_webhook_deliveries_webhook_id', 'webhook_deliveries', ['webhook_id', 'created_at'])
    # worker 只掃待送出的列
    op.execute("CREATE INDEX ix_webhook_deliveries_due ON webhook_deliveries (next_attempt_at) "
               "WHERE status = 'pending'")

    op.create_table(
        'inbound_sources',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('name', sa.String(100), nullable=False, unique=True),
        sa.Column('secret', sa.String(100), nullable=False),
        sa.Column('allowed_types', ARRAY(sa.String(50)), nullable=False, server_default='{}'),
        sa.Column('is_active', sa.Boolean, nullable=False, server_default=sa.true()),
        _ts('last_received_at'), _ts('created_at', False, True),
    )

    op.create_table(
        'inbound_events',
        sa.Column('id', sa.String(32), primary_key=True),
        sa.Column('source_id', sa.String(32), sa.ForeignKey('inbound_sources.id', ondelete='CASCADE'),
                  nullable=False),
        sa.Column('delivery_id', sa.String(100), nullable=False),
        sa.Column('type', sa.String(50), nullable=False),
        sa.Column('status', sa.String(16), nullable=False),
        sa.Column('result', JSONB, nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column('error', sa.String(500), nullable=True),
        _ts('received_at', False, True),
        sa.UniqueConstraint('source_id', 'delivery_id', name='uq_inbound_events_delivery'),
    )
    op.create_index('ix_inbound_events_source_id', 'inbound_events', ['source_id', 'received_at'])


def downgrade() -> None:
    op.drop_table('inbound_events')
    op.drop_table('inbound_sources')
    op.drop_table('webhook_deliveries')
    op.drop_table('webhooks')
