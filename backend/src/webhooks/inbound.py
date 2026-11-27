"""外部推送（inbound）的資料類型處理。

新增類型：寫一個 async handler(session, provider, source, data) -> dict，用 @handler('類型') 註冊。
handler 拋出 ValueError = 資料有誤（422，不必重送）；其他例外 = 暫時失敗（503，可用同一 delivery id 重送）。
"""
from collections.abc import Awaitable, Callable

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from src.embedding import EmbeddingProvider
from src.ingest.pipeline import ingest_document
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
        Document.source == src_name, Document.metadata_['external_id'].astext == item.external_id))).rowcount
    doc = await ingest_document(session, provider, content=item.content, title=item.title, source=src_name,
                                metadata={**item.metadata, 'external_id': item.external_id})
    return {'document_id': doc.id, 'replaced': bool(removed)}
