"""會員自己的 webhook（追蹤通知推送）。"""
from datetime import UTC, datetime

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src import settings
from src.api import throttle
from src.api.common import PageQuery, PageSizeQuery, paginate, reveal_secret, validate_choices
from src.api.common import rotate_secret as _rotate
from src.api.deps import get_current_user
from src.db import get_session
from src.models import User, Webhook, WebhookDelivery, new_id
from src.schemas import DeliveryOut, Page, WebhookCreated, WebhookEventInfo, WebhookIn, WebhookOut, WebhookPatch
from src.webhooks import signing
from src.webhooks.outbound import EVENTS, USER_AGENT, attempt, envelope
from src.webhooks.transport import build_client
from src.webhooks.urls import UnsafeURL, check_url

router = APIRouter(prefix='/me/webhooks', tags=['webhooks'])


def out(h: Webhook) -> WebhookOut:
    return WebhookOut(id=h.id, name=h.name, url=h.url, events=h.events, is_active=h.is_active,
                      disabled_reason=h.disabled_reason, secret_hint=signing.mask(h.secret),
                      consecutive_failures=h.consecutive_failures, last_success_at=h.last_success_at,
                      last_failure_at=h.last_failure_at, created_at=h.created_at)


def _check_events(events: list[str]) -> list[str]:
    return validate_choices(events, (e for e in EVENTS if e != 'ping'), '事件')


async def _check_url(url: str) -> None:
    try:
        await check_url(url)
    except UnsafeURL as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None


async def _own(session: AsyncSession, user: User, hook_id: str) -> Webhook:
    h = await session.get(Webhook, hook_id)
    if h is None or h.user_id != user.id:          # 別人的也回 404，不透露是否存在
        raise HTTPException(status.HTTP_404_NOT_FOUND, '找不到 webhook')
    return h


def http_client(request: Request) -> httpx.AsyncClient | None:
    """lifespan 建立的共用 client（測試時可替換）；沒有時回傳 None，由呼叫端臨時建立。"""
    return getattr(request.app.state, 'webhook_client', None)


@router.get('/events', response_model=list[WebhookEventInfo])
async def list_events():
    return [WebhookEventInfo(event=k, description=v) for k, v in EVENTS.items() if k != 'ping']


@router.get('', response_model=list[WebhookOut])
async def list_webhooks(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    rows = (await session.execute(
        select(Webhook).where(Webhook.user_id == user.id).order_by(Webhook.created_at))).scalars()
    return [out(h) for h in rows]


@router.post('', response_model=WebhookCreated, status_code=status.HTTP_201_CREATED)
async def create_webhook(body: WebhookIn, user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    """secret 只在這裡回傳一次，請立即保存。"""
    count = (await session.execute(select(func.count()).where(Webhook.user_id == user.id))).scalar_one()
    if count >= settings.WEBHOOK_MAX_PER_USER:
        raise HTTPException(status.HTTP_409_CONFLICT, f'每位會員最多 {settings.WEBHOOK_MAX_PER_USER} 個 webhook')
    await _check_url(str(body.url))
    h = Webhook(id=new_id('whk'), user_id=user.id, name=body.name, url=str(body.url),
                events=_check_events(body.events), secret=signing.new_secret(), created_at=datetime.now(UTC))
    session.add(h)
    await session.commit()
    return reveal_secret(WebhookCreated, out(h), h.secret)


@router.patch('/{hook_id}', response_model=WebhookOut)
async def update_webhook(hook_id: str, body: WebhookPatch, user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    h = await _own(session, user, hook_id)
    if body.url is not None:
        await _check_url(str(body.url))
        h.url = str(body.url)
    if body.name is not None:
        h.name = body.name
    if body.events is not None:
        h.events = _check_events(body.events)
    if body.is_active is not None:
        h.is_active = body.is_active
        if body.is_active:                              # 手動重新啟用：清除失敗計數
            h.disabled_reason, h.consecutive_failures = None, 0
    await session.commit()
    return out(h)


@router.delete('/{hook_id}', status_code=status.HTTP_204_NO_CONTENT)
async def delete_webhook(hook_id: str, user: User = Depends(get_current_user),
                         session: AsyncSession = Depends(get_session)):
    await session.delete(await _own(session, user, hook_id))
    await session.commit()


@router.post('/{hook_id}/rotate-secret', response_model=WebhookCreated)
async def rotate_secret(hook_id: str, user: User = Depends(get_current_user),
                        session: AsyncSession = Depends(get_session)):
    """產生新的 secret，舊的立即失效。"""
    h = await _own(session, user, hook_id)
    return reveal_secret(WebhookCreated, out(h), await _rotate(session, h))


@router.post('/{hook_id}/test', response_model=DeliveryOut)
async def send_test(hook_id: str, request: Request, user: User = Depends(get_current_user),
                    session: AsyncSession = Depends(get_session)):
    """立即送出一次 ping（不重試），回傳結果。停用中的 webhook 也可以測試。"""
    h = await _own(session, user, hook_id)
    limit = [(f'webhook-test:{h.id}', settings.WEBHOOK_TEST_PER_MINUTE)]
    throttle.check(limit, window=60, detail=f'測試推送每分鐘最多 {settings.WEBHOOK_TEST_PER_MINUTE} 次，請稍後再試')
    throttle.record(limit[0][0])
    now = datetime.now(UTC)
    did = new_id('dlv')
    d = WebhookDelivery(id=did, webhook_id=h.id, event='ping', created_at=now, next_attempt_at=now,
                        payload=envelope(did, 'ping', {'message': 'StockPulse webhook 測試', 'webhook_id': h.id}, now),
                        status='pending', attempts=0)
    session.add(d)
    # 測試推送不影響 webhook 狀態（失敗計數、自動停用）
    saved = {k: getattr(h, k) for k in ('is_active', 'disabled_reason', 'consecutive_failures',
                                         'last_success_at', 'last_failure_at')}
    shared = http_client(request)
    client = shared or build_client(USER_AGENT)
    try:
        await attempt(client, h, d)
    finally:
        if shared is None:
            await client.aclose()
    for k, v in saved.items():
        setattr(h, k, v)
    if d.status == 'pending':                           # 測試不重試
        d.status = 'failed'
    await session.commit()
    return DeliveryOut.model_validate(d, from_attributes=True)


@router.get('/{hook_id}/deliveries', response_model=Page[DeliveryOut])
async def list_deliveries(hook_id: str, page: int = PageQuery, page_size: int = PageSizeQuery,
                          user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """送出紀錄，新的在前。"""
    h = await _own(session, user, hook_id)
    stmt = (select(WebhookDelivery).where(WebhookDelivery.webhook_id == h.id)
            .order_by(WebhookDelivery.created_at.desc(), WebhookDelivery.id))
    return await paginate(session, stmt, page, page_size, lambda r: DeliveryOut.model_validate(r[0], from_attributes=True))
