"""外部推送（inbound）的資料類型處理。

新增類型：寫一個 async handler(session, provider, source, data) -> dict，用 @handler('類型') 註冊。
handler 拋出 ValueError = 資料有誤（422，不必重送）；其他例外 = 暫時失敗（503，可用同一 delivery id 重送）。
"""
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, ValidationError
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.embedding import EmbeddingProvider
from src.ingest.pipeline import ingest_document
from src.market import importers
from src.models import Document, InboundSource

Handler = Callable[[AsyncSession, EmbeddingProvider, InboundSource, dict], Awaitable[dict]]
HANDLERS: dict[str, tuple[Handler, str]] = {}


def handler(type_: str, description: str):
    def deco(fn: Handler) -> Handler:
        HANDLERS[type_] = (fn, description)
        return fn
    return deco


class DocumentUpsert(BaseModel):
    external_id: str = Field(min_length=1, max_length=200, description='來源端的唯一編號，同編號會覆蓋')
    title: str = Field(default='', max_length=500)
    content: str = Field(min_length=1)
    metadata: dict = Field(default_factory=dict)


@handler('document.upsert', '新增或更新一份文件（切塊並產生向量，可供搜尋）')
async def document_upsert(session: AsyncSession, provider: EmbeddingProvider, source: InboundSource,
                          data: dict) -> dict:
    try:
        item = DocumentUpsert.model_validate(data)
    except ValidationError as e:
        raise ValueError(e.errors(include_url=False, include_context=False)) from None
    src_name = f'inbound:{source.name}'
    removed = (await session.execute(delete(Document).where(
        # @>（contains）可使用 metadata 的 GIN 索引；->> 等值比對用不到
        Document.source == src_name, Document.metadata_.contains({'external_id': item.external_id})))).rowcount
    doc = await ingest_document(session, provider, content=item.content, title=item.title, source=src_name,
                                metadata={**item.metadata, 'external_id': item.external_id})
    return {'document_id': doc.id, 'replaced': bool(removed)}


# ── 台股資料推送（自有爬蟲、第三方來源）──
def _validate(model, data: dict):
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise ValueError(e.errors(include_url=False, include_context=False)) from None


class NewsUpsert(BaseModel):
    url: HttpUrl
    title: str = Field(min_length=1, max_length=500)
    summary: str = Field(default='', max_length=1000, description='摘要（不要送全文）')
    published_at: datetime
    symbols: list[str] | None = Field(default=None, description='相關股票代號；不給時依標題、摘要辨識')


@handler('news.upsert', '新增一則新聞（標題、摘要、連結、時間；同網址只存一次）')
async def news_upsert(session: AsyncSession, provider: EmbeddingProvider, source: InboundSource,
                      data: dict) -> dict:
    item = _validate(NewsUpsert, data)
    created = await importers.insert_news(session, [{
        'source': f'inbound:{source.name}', 'url': str(item.url), 'title': item.title, 'summary': item.summary,
        'published_at': item.published_at if item.published_at.tzinfo else item.published_at.replace(tzinfo=UTC),
        'symbols': [s.upper() for s in item.symbols] if item.symbols is not None else None}])
    await session.commit()
    return {'created': bool(created), 'id': created[0] if created else None}


class AnnouncementUpsert(BaseModel):
    external_id: str = Field(min_length=1, max_length=200)
    symbol: str | None = Field(default=None, pattern=r'^[0-9A-Za-z]{4,6}$')
    company_name: str = Field(default='', max_length=100)
    title: str = Field(min_length=1, max_length=500)
    content: str = Field(default='', max_length=20000)
    url: HttpUrl | None = None
    published_at: datetime


@handler('announcement.upsert', '新增一則公告（同一來源同 external_id 只存一次）')
async def announcement_upsert(session: AsyncSession, provider: EmbeddingProvider, source: InboundSource,
                              data: dict) -> dict:
    item = _validate(AnnouncementUpsert, data)
    created = await importers.insert_announcements(session, [{
        'source': f'inbound:{source.name}', 'external_id': item.external_id,
        'symbol': item.symbol.upper() if item.symbol else None, 'company_name': item.company_name,
        'title': item.title, 'content': item.content, 'clause': '', 'fact_date': None,
        'url': str(item.url) if item.url else None,
        'published_at': item.published_at if item.published_at.tzinfo else item.published_at.replace(tzinfo=UTC)}])
    await session.commit()
    return {'created': bool(created), 'id': created[0] if created else None}


class CorporateActionUpsert(BaseModel):
    symbol: str = Field(pattern=r'^[0-9A-Za-z]{4,6}$')
    action_type: Literal['dividend', 'split', 'capital_reduction']
    ex_date: date = Field(description='除權息日；分割 / 減資為停止買賣前最後交易日的次日或生效日')
    cash_dividend: Decimal | None = None
    stock_dividend_ratio: Decimal | None = None
    ratio: Decimal | None = Field(default=None, gt=0, description='每 1 股換得的新股數')
    payment_date: date | None = None
    effective_date: date | None = None
    note: str = Field(default='', max_length=200)


@handler('corporate_action.upsert', '新增或更新一筆除權息 / 分割 / 減資（股票須已在主檔）')
async def corporate_action_upsert(session: AsyncSession, provider: EmbeddingProvider, source: InboundSource,
                                  data: dict) -> dict:
    item = _validate(CorporateActionUpsert, data)
    if item.action_type != 'dividend' and item.ratio is None:
        raise ValueError('分割 / 減資需提供 ratio')
    n = await importers.upsert_corporate_actions(
        session, None, [{**item.model_dump(), 'symbol': item.symbol.upper()}], source=f'inbound:{source.name}')
    if not n:
        raise ValueError(f'股票主檔沒有 {item.symbol.upper()}')
    await session.commit()
    return {'updated': n}
