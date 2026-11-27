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


class DocumentList(BaseModel):
    items: list[DocumentOut]
    total: int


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
