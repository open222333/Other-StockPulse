"""外部推送（inbound）：接收端點（以簽章驗證）與管理員的來源管理。"""
import json
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src import settings
from src.api.common import (PageQuery, PageSizeQuery, get_or_404, paginate, reveal_secret, rotate_secret,
                            validate_choices)
from src.api.deps import get_provider, require_role
from src.db import SessionLocal, get_session
from src.embedding import EmbeddingProvider
from src.models import InboundEvent, InboundSource, new_id
from src.schemas import (InboundEventOut, InboundSourceCreated, InboundSourceIn, InboundSourceOut,
                         InboundSourcePatch, InboundTypeInfo, Page)
from src.webhooks import signing
from src.webhooks.inbound import HANDLERS

logger = logging.getLogger(__name__)
router = APIRouter(tags=['inbound'])
admin = APIRouter(prefix='/admin/inbound-sources', tags=['inbound'], dependencies=[Depends(require_role('admin'))])


def _reject(code: int, detail: str) -> HTTPException:
    return HTTPException(code, detail)


@router.post('/webhooks/inbound/{source_id}', status_code=status.HTTP_200_OK)
async def receive(source_id: str, request: Request, provider: EmbeddingProvider = Depends(get_provider)):
    """外部服務推送資料。body：{"type": "...", "data": {...}}；標頭見 docs/webhooks.md。

    同一個 X-StockPulse-Delivery 只處理一次（重送回 200 + duplicate=true）；處理失敗（503）可用同一 id 重送。
    """
    length = request.headers.get('content-length')
    if length and length.isdigit() and int(length) > settings.INBOUND_MAX_BODY_BYTES:
        raise _reject(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, 'body 太大')
    body = await request.body()
    if len(body) > settings.INBOUND_MAX_BODY_BYTES:
        raise _reject(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, 'body 太大')

    async with SessionLocal() as session:
        source = await session.get(InboundSource, source_id)
        # 來源不存在、停用、簽章錯誤都回同一個 401，不透露來源是否存在
        problem = 'unknown_source' if source is None or not source.is_active else signing.verify(
            source.secret, request.headers.get(signing.HEADER_TIMESTAMP), body,
            request.headers.get(signing.HEADER_SIGNATURE), tolerance=settings.INBOUND_TOLERANCE_SECONDS)
        if problem:
            logger.info('inbound 拒絕 source=%s reason=%s', source_id, problem)
            raise _reject(status.HTTP_401_UNAUTHORIZED, '簽章驗證失敗')

        delivery_id = (request.headers.get(signing.HEADER_DELIVERY) or '').strip()
        if not delivery_id or len(delivery_id) > 100:
            raise _reject(status.HTTP_400_BAD_REQUEST, f'缺少 {signing.HEADER_DELIVERY}（1–100 字元，每次推送唯一）')
        try:
            msg = json.loads(body)
        except ValueError:
            raise _reject(status.HTTP_400_BAD_REQUEST, 'body 不是 JSON') from None
        if not isinstance(msg, dict) or not isinstance(msg.get('type'), str) or not isinstance(msg.get('data'), dict):
            raise _reject(status.HTTP_422_UNPROCESSABLE_ENTITY, 'body 格式：{"type": "...", "data": {...}}')
        type_ = msg['type']
        if type_ not in HANDLERS:
            raise _reject(status.HTTP_422_UNPROCESSABLE_ENTITY, f'不支援的類型：{type_}（可用：{", ".join(HANDLERS)}）')
        if source.allowed_types and type_ not in source.allowed_types:
            raise _reject(status.HTTP_403_FORBIDDEN, f'此來源不允許推送 {type_}')

        existing = (await session.execute(select(InboundEvent).where(
            InboundEvent.source_id == source.id, InboundEvent.delivery_id == delivery_id))).scalar_one_or_none()
        if existing and existing.status == 'processed':
            return {'id': existing.id, 'status': 'processed', 'duplicate': True, 'result': existing.result}
        event = existing or InboundEvent(id=new_id('ibe'), source_id=source.id, delivery_id=delivery_id,
                                         type=type_, status='failed', received_at=datetime.now(UTC))
        event.type = type_
        source.last_received_at = datetime.now(UTC)
        if existing is None:
            session.add(event)
        try:
            await session.commit()                      # 先佔住 delivery id，避免同時重送處理兩次
        except IntegrityError:
            await session.rollback()
            return JSONResponse({'detail': '同一個 delivery 正在處理中'}, status_code=status.HTTP_409_CONFLICT)

    fn, _ = HANDLERS[type_]
    async with SessionLocal() as work:
        try:
            result = await fn(work, provider, source, msg['data'])
            code, ev_status, error = 200, 'processed', None
        except ValueError as e:
            await work.rollback()
            result, code, ev_status, error = {}, 422, 'failed', str(e)[:500]
        except Exception as e:  # noqa: BLE001 - 暫時性錯誤（例如 Embedding 服務無回應），可重送
            await work.rollback()
            logger.exception('inbound 處理失敗 source=%s delivery=%s', source_id, delivery_id)
            result, code, ev_status, error = {}, 503, 'failed', f'{type(e).__name__}'
    async with SessionLocal() as session:
        ev = await session.get(InboundEvent, event.id)
        ev.status, ev.result, ev.error = ev_status, result, error
        await session.commit()
    payload = {'id': event.id, 'status': ev_status, 'duplicate': False, 'result': result}
    if error:
        payload['error'] = error
    return JSONResponse(payload, status_code=code)


# ── 管理員：推送來源 ──
def _out(s: InboundSource) -> InboundSourceOut:
    return InboundSourceOut(id=s.id, name=s.name, allowed_types=s.allowed_types, is_active=s.is_active,
                            secret_hint=signing.mask(s.secret), last_received_at=s.last_received_at,
                            created_at=s.created_at, endpoint=f'/api/v1/webhooks/inbound/{s.id}')


def _check_types(types: list[str]) -> list[str]:
    return validate_choices(types, HANDLERS, '類型')


async def _get(session: AsyncSession, source_id: str) -> InboundSource:
    return await get_or_404(session, InboundSource, source_id, '推送來源')


@admin.get('/types', response_model=list[InboundTypeInfo])
async def list_types():
    return [InboundTypeInfo(type=k, description=d) for k, (_, d) in HANDLERS.items()]


@admin.get('', response_model=Page[InboundSourceOut])
async def list_sources(page: int = PageQuery, page_size: int = PageSizeQuery,
                       session: AsyncSession = Depends(get_session)):
    stmt = select(InboundSource).order_by(InboundSource.created_at, InboundSource.id)
    return await paginate(session, stmt, page, page_size, lambda r: _out(r[0]))


@admin.post('', response_model=InboundSourceCreated, status_code=status.HTTP_201_CREATED)
async def create_source(body: InboundSourceIn, session: AsyncSession = Depends(get_session)):
    """secret 只在這裡回傳一次。"""
    s = InboundSource(id=new_id('src'), name=body.name, allowed_types=_check_types(body.allowed_types),
                      secret=signing.new_secret(), created_at=datetime.now(UTC))
    session.add(s)
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(status.HTTP_409_CONFLICT, '名稱已存在') from None
    return reveal_secret(InboundSourceCreated, _out(s), s.secret)


@admin.patch('/{source_id}', response_model=InboundSourceOut)
async def update_source(source_id: str, body: InboundSourcePatch, session: AsyncSession = Depends(get_session)):
    s = await _get(session, source_id)
    if body.allowed_types is not None:
        s.allowed_types = _check_types(body.allowed_types)
    if body.is_active is not None:
        s.is_active = body.is_active
    await session.commit()
    return _out(s)


@admin.delete('/{source_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(source_id: str, session: AsyncSession = Depends(get_session)):
    await session.delete(await _get(session, source_id))
    await session.commit()


@admin.post('/{source_id}/rotate-secret', response_model=InboundSourceCreated)
async def rotate_source_secret(source_id: str, session: AsyncSession = Depends(get_session)):
    s = await _get(session, source_id)
    return reveal_secret(InboundSourceCreated, _out(s), await rotate_secret(session, s))


@admin.get('/{source_id}/events', response_model=Page[InboundEventOut])
async def list_source_events(source_id: str, page: int = PageQuery, page_size: int = PageSizeQuery,
                             session: AsyncSession = Depends(get_session)):
    """收件紀錄，新的在前。"""
    await _get(session, source_id)
    stmt = (select(InboundEvent).where(InboundEvent.source_id == source_id)
            .order_by(InboundEvent.received_at.desc(), InboundEvent.id))
    return await paginate(session, stmt, page, page_size,
                          lambda r: InboundEventOut.model_validate(r[0], from_attributes=True))
