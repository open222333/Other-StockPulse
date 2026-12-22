"""資料模型：documents 1─* chunks 1─* embeddings（每個模型一筆）；users（會員 / 管理員）；webhooks（推送）；
台股資料（stocks、daily_prices、corporate_actions、institutional_trades、announcements、news_items）；
爬蟲排程（crawler_jobs、crawler_runs）。

價格、金額、比例一律 NUMERIC（Decimal），不用 float；交易日為台北時間的 Date；時間戳以 UTC 儲存。
"""
import uuid
from datetime import date, datetime
from decimal import Decimal

from pgvector.sqlalchemy import Vector
from sqlalchemy import (BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text,
                        UniqueConstraint, func)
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
    token_version: Mapped[int] = mapped_column(Integer, default=0)   # 改密碼時遞增，舊 token 失效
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


# ── 台股資料 ──
MARKETS = ('TWSE', 'TPEX')          # 上市、上櫃（興櫃暫不納入；market 欄位保留擴充空間）
PRICE = Numeric(14, 4)
RATIO = Numeric(18, 8)


class Stock(Base):
    """股票主檔。代號在上市櫃之間不重複，轉市時代號不變、market 會更新，所以以 symbol 為主鍵。
    kind：stock（公司股票，來自公司基本資料）/ etf（ETF、ETN 等，由每日行情補建）。"""
    __tablename__ = 'stocks'

    symbol: Mapped[str] = mapped_column(String(10), primary_key=True)
    market: Mapped[str] = mapped_column(String(8), index=True)
    name: Mapped[str] = mapped_column(String(100), default='')
    short_name: Mapped[str] = mapped_column(String(50), default='')
    kind: Mapped[str] = mapped_column(String(8), default='stock')
    industry_code: Mapped[str | None] = mapped_column(String(8), nullable=True)
    industry: Mapped[str | None] = mapped_column(String(50), nullable=True)
    listed_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class DailyPrice(Base):
    """每日收盤行情。volume = 成交股數，turnover = 成交金額（元），transactions = 成交筆數。
    當日無成交時開高低收為 NULL。market 記錄當天所屬市場。"""
    __tablename__ = 'daily_prices'

    symbol: Mapped[str] = mapped_column(ForeignKey('stocks.symbol', ondelete='CASCADE', onupdate='CASCADE'),
                                        primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    market: Mapped[str] = mapped_column(String(8))
    open: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    high: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    low: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    close: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    change: Mapped[Decimal | None] = mapped_column(PRICE, nullable=True)
    volume: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    turnover: Mapped[Decimal | None] = mapped_column(Numeric(20, 0), nullable=True)
    transactions: Mapped[int | None] = mapped_column(Integer, nullable=True)


class CorporateAction(Base):
    """公司行動。action_type：dividend（除權息）/ split（分割）/ capital_reduction（減資）。
    dividend：cash_dividend = 每股現金股利（元），stock_dividend_ratio = 來源公告的配股比例。
    split / capital_reduction：ratio = 每 1 股舊股換得的新股數（分割 > 1、減資 < 1），effective_date = 生效日。"""
    __tablename__ = 'corporate_actions'
    __table_args__ = (UniqueConstraint('symbol', 'action_type', 'ex_date', name='uq_corporate_actions_event'),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('cav'))
    symbol: Mapped[str] = mapped_column(ForeignKey('stocks.symbol', ondelete='CASCADE', onupdate='CASCADE'),
                                        index=True)
    market: Mapped[str] = mapped_column(String(8))
    action_type: Mapped[str] = mapped_column(String(24))
    ex_date: Mapped[date] = mapped_column(Date, index=True)
    cash_dividend: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    stock_dividend_ratio: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    ratio: Mapped[Decimal | None] = mapped_column(RATIO, nullable=True)
    payment_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    effective_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    source: Mapped[str] = mapped_column(String(100))
    note: Mapped[str] = mapped_column(String(200), default='')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class InstitutionalTrade(Base):
    """三大法人買賣超（股數，正 = 買超）。foreign_net 含外資自營商。"""
    __tablename__ = 'institutional_trades'

    symbol: Mapped[str] = mapped_column(ForeignKey('stocks.symbol', ondelete='CASCADE', onupdate='CASCADE'),
                                        primary_key=True)
    trade_date: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    market: Mapped[str] = mapped_column(String(8))
    foreign_net: Mapped[int] = mapped_column(BigInteger)
    trust_net: Mapped[int] = mapped_column(BigInteger)
    dealer_net: Mapped[int] = mapped_column(BigInteger)
    total_net: Mapped[int] = mapped_column(BigInteger)


class Announcement(Base):
    """重大訊息 / 公告（公開資訊觀測站經證交所、櫃買 OpenAPI，或外部推送）。(source, external_id) 唯一。"""
    __tablename__ = 'announcements'
    __table_args__ = (UniqueConstraint('source', 'external_id', name='uq_announcements_external'),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('ann'))
    source: Mapped[str] = mapped_column(String(100))
    external_id: Mapped[str] = mapped_column(String(200))
    symbol: Mapped[str | None] = mapped_column(String(10), nullable=True, index=True)
    company_name: Mapped[str] = mapped_column(String(100), default='')
    title: Mapped[str] = mapped_column(String(500))
    content: Mapped[str] = mapped_column(Text, default='')
    clause: Mapped[str] = mapped_column(String(100), default='')
    fact_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    url: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class NewsItem(Base):
    """新聞：只存標題、摘要、來源連結與發布時間，不存全文。url 唯一（同一則新聞只存一次）。"""
    __tablename__ = 'news_items'

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('nws'))
    source: Mapped[str] = mapped_column(String(100), index=True)
    url: Mapped[str] = mapped_column(String(2000), unique=True)
    title: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str] = mapped_column(String(1000), default='')
    symbols: Mapped[list[str]] = mapped_column(ARRAY(String(10)), default=list)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── 爬蟲排程 ──
class CrawlerJob(Base):
    """排程工作設定（管理後台可調整）。schedule 為 cron（台北時間），config 依工作而定（例如新聞 RSS 來源）。"""
    __tablename__ = 'crawler_jobs'

    name: Mapped[str] = mapped_column(String(50), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    schedule: Mapped[str] = mapped_column(String(100))
    config: Mapped[dict] = mapped_column(JSONB, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now())


class CrawlerRun(Base):
    """一次執行紀錄。status：running / success / failed / skipped；trigger：schedule / manual。"""
    __tablename__ = 'crawler_runs'

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=lambda: new_id('run'))
    job: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(16))
    trigger: Mapped[str] = mapped_column(String(16))
    rows: Mapped[int] = mapped_column(Integer, default=0)
    message: Mapped[str] = mapped_column(String(1000), default='')
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


# ── 會員 ──
class WatchlistItem(Base):
    """會員自選股。(user_id, symbol) 唯一；sort_order 小的排前面。只記代號，不記任何持股數量或金額。"""
    __tablename__ = 'watchlist_items'

    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    symbol: Mapped[str] = mapped_column(ForeignKey('stocks.symbol', ondelete='CASCADE', onupdate='CASCADE'),
                                        primary_key=True, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
