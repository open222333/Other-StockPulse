from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl


class DocumentIn(BaseModel):
    content: str = Field(min_length=1, description='文件全文，會自動切塊並產生向量')
    title: str = ''
    source: str = 'manual'
    workspace_id: str = 'default'
    metadata: dict = Field(default_factory=dict)


class ChunkOut(BaseModel):
    id: str
    seq: int
    content: str


class DocumentOut(BaseModel):
    id: str
    title: str
    source: str
    workspace_id: str
    metadata: dict
    chunk_count: int
    created_at: datetime | None = None
    chunks: list[ChunkOut] | None = None


class SearchFilters(BaseModel):
    workspace_id: str = 'default'
    source: list[str] | None = None
    metadata: dict | None = None
    document_ids: list[str] | None = None


class SearchIn(BaseModel):
    query: str = Field(min_length=1)
    mode: Literal['vector', 'fulltext', 'hybrid'] | None = None
    filters: SearchFilters = Field(default_factory=SearchFilters)
    limit: int = Field(5, ge=1, le=100)


class SearchHit(BaseModel):
    chunk_id: str
    document_id: str
    title: str
    content: str
    score: float
    scores: dict


class SearchOut(BaseModel):
    mode: str
    model: str
    results: list[SearchHit]


# ── 會員 ──
USERNAME_PATTERN = r'^[A-Za-z0-9_.-]{3,32}$'


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=255, description='帳號或 Email')
    password: str = Field(min_length=1, max_length=256)


class RegisterIn(BaseModel):
    username: str = Field(pattern=USERNAME_PATTERN, description='3–32 字元：英數字、底線、點、減號')
    password: str = Field(min_length=8, max_length=256)
    email: str | None = Field(default=None, max_length=255, pattern=r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
    name: str = Field(default='', max_length=100)


class PasswordChangeIn(BaseModel):
    old_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=8, max_length=256)


class UserOut(BaseModel):
    id: str
    username: str
    name: str
    email: str | None = None
    role: Literal['admin', 'operator', 'viewer']


class SessionOut(BaseModel):
    access_token: str
    token_type: str = 'bearer'
    expires_in: int
    user: UserOut


# ── Webhook（會員推送）──
class WebhookIn(BaseModel):
    url: HttpUrl
    name: str = Field(default='', max_length=100)
    events: list[str] = Field(default_factory=list, description='訂閱的事件；空陣列 = 全部')


class WebhookPatch(BaseModel):
    url: HttpUrl | None = None
    name: str | None = Field(default=None, max_length=100)
    events: list[str] | None = None
    is_active: bool | None = None


class WebhookOut(BaseModel):
    id: str
    name: str
    url: str
    events: list[str]
    is_active: bool
    disabled_reason: str | None = None
    secret_hint: str
    consecutive_failures: int
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    created_at: datetime | None = None


class WebhookCreated(WebhookOut):
    secret: str = Field(description='只會顯示這一次，請保存起來用來驗證簽章')


class WebhookEventInfo(BaseModel):
    event: str
    description: str


class DeliveryOut(BaseModel):
    id: str
    event: str
    status: Literal['pending', 'success', 'failed']
    attempts: int
    response_status: int | None = None
    error: str | None = None
    duration_ms: int | None = None
    next_attempt_at: datetime | None = None
    created_at: datetime | None = None
    delivered_at: datetime | None = None


# ── 外部推送（inbound）──
class InboundSourceIn(BaseModel):
    name: str = Field(pattern=r'^[a-z0-9][a-z0-9_-]{1,99}$', description='小寫英數字、底線、減號，例如 my-crawler')
    allowed_types: list[str] = Field(default_factory=list, description='允許的類型；空陣列 = 全部')


class InboundSourcePatch(BaseModel):
    allowed_types: list[str] | None = None
    is_active: bool | None = None


class InboundSourceOut(BaseModel):
    id: str
    name: str
    endpoint: str
    allowed_types: list[str]
    is_active: bool
    secret_hint: str
    last_received_at: datetime | None = None
    created_at: datetime | None = None


class InboundSourceCreated(InboundSourceOut):
    secret: str = Field(description='只會顯示這一次')


class InboundTypeInfo(BaseModel):
    type: str
    description: str


class InboundEventOut(BaseModel):
    id: str
    delivery_id: str
    type: str
    status: str
    result: dict
    error: str | None = None
    received_at: datetime | None = None


# ── 台股資料（公開端點）──
# 價格、金額、比例為 Decimal，JSON 輸出為字串（例如 "612.0000"）；日期為台北時間交易日 YYYY-MM-DD
from datetime import date  # noqa: E402
from decimal import Decimal  # noqa: E402
from typing import Annotated, Generic, TypeVar  # noqa: E402

from pydantic import PlainSerializer  # noqa: E402

T = TypeVar('T')
# Decimal 一律輸出為定點字串（不用科學記號，例如 "15300000000" 而非 "1.53E+10"）
Num = Annotated[Decimal, PlainSerializer(lambda d: format(d, 'f'), return_type=str, when_used='json')]
Market = Literal['TWSE', 'TPEX']


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class StockOut(BaseModel):
    symbol: str
    market: Market
    name: str
    short_name: str
    kind: Literal['stock', 'etf']
    industry: str | None = None
    listed_date: date | None = None
    is_active: bool


class PriceOut(BaseModel):
    trade_date: date
    open: Num | None = None
    high: Num | None = None
    low: Num | None = None
    close: Num | None = None
    change: Num | None = None
    volume: int | None = Field(None, description='成交股數')
    turnover: Num | None = Field(None, description='成交金額（元）')
    transactions: int | None = None


class StockPricesOut(BaseModel):
    symbol: str
    market: Market
    items: list[PriceOut]


class BatchPriceOut(PriceOut):
    market: Market = Field(description='該交易日所屬市場')
    symbol: str


class BatchPricesOut(BaseModel):
    items: list[BatchPriceOut]
    stocks: list[StockOut] = Field(description='查詢到的股票（market 為目前所屬市場，轉上市櫃時會與查詢時不同）')
    missing: list[str] = Field(description='查無的代號')


class CorporateActionOut(BaseModel):
    id: str
    symbol: str
    market: Market
    name: str = ''
    action_type: Literal['dividend', 'split', 'capital_reduction']
    ex_date: date
    cash_dividend: Num | None = Field(None, description='每股現金股利（元）')
    stock_dividend_ratio: Num | None = Field(None, description='配股比例（依來源公告）')
    ratio: Num | None = Field(None, description='分割 / 減資：每 1 股換得的新股數')
    payment_date: date | None = None
    effective_date: date | None = None
    source: str
    note: str = ''


class InstitutionalOut(BaseModel):
    symbol: str
    market: Market
    name: str = ''
    trade_date: date
    foreign_net: int = Field(description='外資（含外資自營商）買賣超股數')
    trust_net: int = Field(description='投信買賣超股數')
    dealer_net: int = Field(description='自營商買賣超股數')
    total_net: int = Field(description='三大法人合計買賣超股數')


class AnnouncementOut(BaseModel):
    id: str
    source: str
    symbol: str | None = None
    company_name: str
    title: str
    content: str
    clause: str
    fact_date: date | None = None
    url: str | None = None
    published_at: datetime


class NewsOut(BaseModel):
    id: str
    source: str
    url: str
    title: str
    summary: str
    symbols: list[str]
    published_at: datetime


class MoverOut(BaseModel):
    symbol: str
    market: Market
    name: str
    close: Num | None = None
    change: Num | None = None
    change_percent: Num | None = Field(None, description='漲跌幅（%），小數 2 位')
    volume: int | None = None


class MarketStatOut(BaseModel):
    market: Market
    trade_date: date | None = None
    up: int
    down: int
    unchanged: int
    turnover: Num = Field(description='成交金額合計（元）')


class MarketOverviewOut(BaseModel):
    trade_date: date | None = None
    markets: list[MarketStatOut]
    gainers: list[MoverOut]
    losers: list[MoverOut]
    most_active: list[MoverOut]


# ── 爬蟲（管理後台）──
class CrawlerRunOut(BaseModel):
    id: str
    job: str
    status: Literal['running', 'success', 'failed', 'skipped']
    trigger: Literal['schedule', 'manual']
    rows: int
    message: str
    started_at: datetime | None = None
    finished_at: datetime | None = None


class CrawlerJobOut(BaseModel):
    name: str
    title: str
    description: str
    enabled: bool
    schedule: str
    config: dict
    next_run_at: datetime | None = None
    last_run: CrawlerRunOut | None = None


class NewsFeedIn(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    url: HttpUrl


class CrawlerJobPatch(BaseModel):
    enabled: bool | None = None
    schedule: str | None = Field(default=None, max_length=100, description='cron（台北時間），例如 "40 14 * * 1-5"')
    config: dict | None = Field(default=None, description='整個取代；新聞為 {"feeds": [{"name", "url"}]}')


# ── 自選股 ──
class WatchlistItemOut(BaseModel):
    symbol: str
    market: Market
    name: str
    short_name: str
    kind: Literal['stock', 'etf']
    sort_order: int
    added_at: datetime | None = None
    trade_date: date | None = Field(None, description='最新收盤價的交易日')
    close: Num | None = None
    change: Num | None = None
    change_percent: Num | None = Field(None, description='漲跌幅（%），小數 2 位')


class WatchlistOrderIn(BaseModel):
    symbols: list[str] = Field(description='依新順序排列的代號；未列出的排在後面，順序不變', max_length=500)


# ── 管理後台：使用者 ──
Role = Literal['admin', 'operator', 'viewer']


class AdminUserOut(BaseModel):
    id: str
    username: str
    name: str
    email: str | None = None
    role: Role
    is_active: bool
    created_at: datetime | None = None
    last_login_at: datetime | None = None
    watchlist_count: int = 0
    webhook_count: int = 0


class AdminUserPatch(BaseModel):
    name: str | None = Field(default=None, max_length=100)
    role: Role | None = None
    is_active: bool | None = None


class PasswordResetIn(BaseModel):
    new_password: str | None = Field(default=None, min_length=8, max_length=256,
                                     description='留空則產生一組臨時密碼（只回傳這一次）')


class PasswordResetOut(BaseModel):
    temporary_password: str | None = Field(None, description='系統產生的臨時密碼；有指定 new_password 時為 null')
