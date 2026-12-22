"""會員推送（outbound）：產生 delivery → worker 送出 → 失敗依退避時間重試。

其他模組觸發事件：
    await dispatch(session, 'announcement.created', data, user_ids=[...])
"""
import asyncio
import json
import logging
import time
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy import delete, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src import settings
from src.models import Webhook, WebhookDelivery, new_id
from src.webhooks import signing
from src.webhooks.urls import UnsafeURL, check_url

logger = logging.getLogger(__name__)

# 事件 → 說明（會員可訂閱的事件；ping 為測試用，一律送出）
EVENTS: dict[str, str] = {
    'announcement.created': '自選股有新的重大訊息 / 公告（公開資訊觀測站）',
    'news.created': '自選股有新的新聞（標題、摘要與來源連結）',
    'institutional.changed': '自選股當日三大法人買賣超公布',
    'corporate_action.created': '自選股有新的除權息 / 分割 / 減資公告',
    'news_event.created': '自選股有新的新聞事件（多來源歸併後；事件歸併完成後才會送出）',
    'ping': '測試推送',
}
# 第 n 次失敗後等多久再試（秒）；全部用完即標記 failed（共 1 + len 次）
RETRY_DELAYS = (60, 300, 1800, 7200, 21600)
MAX_ATTEMPTS = 1 + len(RETRY_DELAYS)
USER_AGENT = 'StockPulse-Webhook/1.0'


def _now() -> datetime:
    return datetime.now(UTC)


def envelope(delivery_id: str, event: str, data: dict, created_at: datetime) -> dict:
    return {'id': delivery_id, 'event': event, 'created_at': created_at.isoformat(), 'data': data}


async def dispatch(session: AsyncSession, event: str, data: dict, *,
                   user_ids: Iterable[str] | None = None) -> int:
    """為訂閱此事件的 webhook 建立待送出的 delivery（呼叫端負責 commit）。回傳建立數。

    user_ids=None 代表所有會員（例如全站公告）；追蹤通知請傳入有追蹤該股票的會員。
    """
    if event not in EVENTS:
        raise ValueError(f'未知事件：{event}')
    q = select(Webhook).where(Webhook.is_active.is_(True),
                              or_(Webhook.events == [], Webhook.events.any(event)))
    if user_ids is not None:
        ids = list(user_ids)
        if not ids:
            return 0
        q = q.where(Webhook.user_id.in_(ids))
    now = _now()
    hooks = (await session.execute(q)).scalars().all()
    for h in hooks:
        did = new_id('dlv')
        session.add(WebhookDelivery(id=did, webhook_id=h.id, event=event, payload=envelope(did, event, data, now),
                                    next_attempt_at=now, created_at=now))
    return len(hooks)


def build_request(hook: Webhook, delivery: WebhookDelivery, timestamp: int | None = None) -> tuple[bytes, dict]:
    body = json.dumps(delivery.payload, ensure_ascii=False, separators=(',', ':')).encode()
    ts = timestamp or int(time.time())
    headers = {
        'Content-Type': 'application/json',
        'User-Agent': USER_AGENT,
        signing.HEADER_EVENT: delivery.event,
        signing.HEADER_DELIVERY: delivery.id,
        signing.HEADER_TIMESTAMP: str(ts),
        signing.HEADER_SIGNATURE: signing.sign(hook.secret, ts, body),
    }
    return body, headers


async def attempt(client: httpx.AsyncClient, hook: Webhook, delivery: WebhookDelivery) -> None:
    """送出一次並更新 delivery / webhook 狀態（不 commit）。"""
    delivery.attempts += 1
    started = time.monotonic()
    status_code: int | None = None
    error: str | None = None
    try:
        await check_url(hook.url)                       # 送出前再檢查一次（DNS 可能改變）
        body, headers = build_request(hook, delivery)
        r = await client.post(hook.url, content=body, headers=headers,
                              timeout=settings.WEBHOOK_TIMEOUT, follow_redirects=False)
        status_code = r.status_code
        if not 200 <= r.status_code < 300:
            error = f'HTTP {r.status_code}'
    except UnsafeURL as e:
        error = f'unsafe_url: {e}'
    except httpx.TimeoutException:
        error = 'timeout'
    except httpx.HTTPError as e:
        error = f'{type(e).__name__}'
    delivery.duration_ms = int((time.monotonic() - started) * 1000)
    delivery.response_status = status_code
    now = _now()

    if error is None:
        delivery.status, delivery.error, delivery.delivered_at = 'success', None, now
        hook.consecutive_failures, hook.last_success_at = 0, now
        return

    delivery.error = error[:500]
    hook.last_failure_at = now
    hook.consecutive_failures += 1
    permanent = status_code == 410 or error.startswith('unsafe_url')   # 410 Gone：接收端表示不要再送
    if permanent or delivery.attempts >= MAX_ATTEMPTS:
        delivery.status = 'failed'
    else:
        delivery.next_attempt_at = now + timedelta(seconds=RETRY_DELAYS[delivery.attempts - 1])
    if status_code == 410:
        hook.is_active, hook.disabled_reason = False, '接收端回應 410 Gone'
    elif hook.consecutive_failures >= settings.WEBHOOK_DISABLE_AFTER_FAILURES:
        hook.is_active = False
        hook.disabled_reason = f'連續失敗 {hook.consecutive_failures} 次，已自動停用'


async def process_due(session: AsyncSession, client: httpx.AsyncClient, limit: int = 20) -> int:
    """送出到期的 delivery；以 FOR UPDATE SKIP LOCKED 鎖定，多個 worker 不會重複送。回傳處理數。"""
    rows = (await session.execute(
        select(WebhookDelivery, Webhook)
        .join(Webhook, Webhook.id == WebhookDelivery.webhook_id)
        .where(WebhookDelivery.status == 'pending', WebhookDelivery.next_attempt_at <= _now())
        .order_by(WebhookDelivery.next_attempt_at).limit(limit)
        .with_for_update(of=WebhookDelivery, skip_locked=True)
    )).all()
    for delivery, hook in rows:
        if not hook.is_active:
            delivery.status, delivery.error = 'failed', 'webhook_disabled'
            continue
        await attempt(client, hook, delivery)
    await session.commit()
    return len(rows)


async def cleanup(session: AsyncSession) -> tuple[int, int]:
    """刪除超過保存期限的送出紀錄（成功 / 失敗，不含待重試）與外部推送收件紀錄。回傳刪除筆數。"""
    from src.models import InboundEvent
    now = _now()
    n_dlv = n_ibe = 0
    if settings.WEBHOOK_DELIVERY_RETENTION_DAYS > 0:
        cutoff = now - timedelta(days=settings.WEBHOOK_DELIVERY_RETENTION_DAYS)
        n_dlv = (await session.execute(delete(WebhookDelivery).where(
            WebhookDelivery.status != 'pending', WebhookDelivery.created_at < cutoff))).rowcount
    if settings.INBOUND_EVENT_RETENTION_DAYS > 0:
        cutoff = now - timedelta(days=settings.INBOUND_EVENT_RETENTION_DAYS)
        n_ibe = (await session.execute(delete(InboundEvent).where(InboundEvent.received_at < cutoff))).rowcount
    await session.commit()
    return n_dlv, n_ibe


CLEANUP_INTERVAL = 3600.0


async def run_worker(stop: asyncio.Event, client: httpx.AsyncClient) -> None:
    """API 啟動時在背景執行（WEBHOOK_WORKER_ENABLED=true）。client 由 lifespan 建立（見 webhooks/transport.py）。
    每小時順便清除過期的送出 / 收件紀錄。"""
    from src.db import SessionLocal
    last_cleanup = 0.0
    while not stop.is_set():
        try:
            async with SessionLocal() as s:
                n = await process_due(s, client)
            if time.monotonic() - last_cleanup > CLEANUP_INTERVAL:
                last_cleanup = time.monotonic()
                async with SessionLocal() as s:
                    n_dlv, n_ibe = await cleanup(s)
                if n_dlv or n_ibe:
                    logger.info('已清除過期紀錄：送出 %d 筆、收件 %d 筆', n_dlv, n_ibe)
        except Exception:  # noqa: BLE001 - worker 不可因單次錯誤停止
            logger.exception('webhook worker 執行失敗')
            n = 0
        if n == 0:
            try:
                await asyncio.wait_for(stop.wait(), timeout=settings.WEBHOOK_POLL_SECONDS)
            except TimeoutError:
                pass
