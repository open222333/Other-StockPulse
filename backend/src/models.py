"""資料模型：documents 1─* chunks 1─* embeddings（每個模型一筆）；users（會員 / 管理員）；webhooks（推送）。"""
import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from src import settings


def new_id(prefix: str) -> str:
    return f'{prefix}_{uuid.uuid4().hex[:16]}'


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = 'documents'

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('doc'))
    workspace_id: Mapped[str] = mapped_column(String(64), index=True, default='default')
    title: Mapped[str] = mapped_column(String(500), default='')
    source: Mapped[str] = mapped_column(String(100), index=True, default='manual')
    metadata_: Mapped[dict] = mapped_column('metadata', JSONB, default=dict)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())

    chunks: Mapped[list['Chunk']] = relationship(back_populates='document', cascade='all, delete-orphan',
                                                 passive_deletes=True, order_by='Chunk.seq')


class Chunk(Base):
    __tablename__ = 'chunks'

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('chk'))
    document_id: Mapped[str] = mapped_column(ForeignKey('documents.id', ondelete='CASCADE'), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)

    document: Mapped[Document] = relationship(back_populates='chunks')
    embeddings: Mapped[list['Embedding']] = relationship(cascade='all, delete-orphan', passive_deletes=True)


class Embedding(Base):
    __tablename__ = 'embeddings'

    chunk_id: Mapped[str] = mapped_column(ForeignKey('chunks.id', ondelete='CASCADE'), primary_key=True)
    model_name: Mapped[str] = mapped_column(String(200), primary_key=True)
    dim: Mapped[int] = mapped_column(Integer)
    embedding = mapped_column(Vector(settings.EMBEDDING_DIM))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Base):
    """會員。role：admin（管理後台）/ operator（保留給資料維運）/ viewer（一般會員）。"""
    __tablename__ = 'users'

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('usr'))
    username: Mapped[str] = mapped_column(String(32))  # 唯一性：migration 0002 的 lower(username) 索引
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)  # 存小寫；唯一性同上
    name: Mapped[str] = mapped_column(String(100), default='')
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default='viewer')
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Webhook(Base):
    """會員的推送目標（outbound）。secret 用來產生 HMAC 簽章，只在建立 / 重設時回傳一次。"""
    __tablename__ = 'webhooks'

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('whk'))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(100), default='')
    url: Mapped[str] = mapped_column(String(2000))
    secret: Mapped[str] = mapped_column(String(100))
    events: Mapped[list[str]] = mapped_column(ARRAY(String(50)), default=list)   # 空陣列 = 全部事件
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    disabled_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    consecutive_failures: Mapped[int] = mapped_column(Integer, default=0)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_failure_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class WebhookDelivery(Base):
    """一次推送（含重試）。status：pending / success / failed。"""
    __tablename__ = 'webhook_deliveries'

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('dlv'))
    webhook_id: Mapped[str] = mapped_column(ForeignKey('webhooks.id', ondelete='CASCADE'), index=True)
    event: Mapped[str] = mapped_column(String(50))
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default='pending')
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    response_status: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    duration_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class InboundSource(Base):
    """外部推送來源（inbound），由管理員建立；外部服務以 secret 簽章推送資料。"""
    __tablename__ = 'inbound_sources'

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('src'))
    name: Mapped[str] = mapped_column(String(100), unique=True)
    secret: Mapped[str] = mapped_column(String(100))
    allowed_types: Mapped[list[str]] = mapped_column(ARRAY(String(50)), default=list)   # 空陣列 = 全部支援的類型
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    last_received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class InboundEvent(Base):
    """收到的推送；(source_id, delivery_id) 唯一，用來防重送。status：processed / failed。"""
    __tablename__ = 'inbound_events'
    __table_args__ = (UniqueConstraint('source_id', 'delivery_id', name='uq_inbound_events_delivery'),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('ibe'))
    source_id: Mapped[str] = mapped_column(ForeignKey('inbound_sources.id', ondelete='CASCADE'), index=True)
    delivery_id: Mapped[str] = mapped_column(String(100))
    type: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(16))
    result: Mapped[dict] = mapped_column(JSONB, default=dict)
    error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
