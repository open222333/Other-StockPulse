"""會員 webhook（整合測試，需 TEST_DATABASE_URL）。"""
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select, update

from src.webhooks import signing

PUBLIC = 'https://hooks.example.com/stockpulse'


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    async def fake(host, port):
        return ['10.0.0.9'] if host == 'internal.example.com' else ['93.184.215.14']
    monkeypatch.setattr('src.webhooks.urls._resolve', fake)


class Receiver:
    """假的接收端：記錄收到的請求，回應可設定。"""
    def __init__(self):
        self.requests: list[httpx.Request] = []
        self.status = 200
        self.raise_timeout = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if self.raise_timeout:
            raise httpx.ReadTimeout('slow', request=request)
        return httpx.Response(self.status, text='ok')


@pytest.fixture
async def receiver():
    from src.main import app
    r = Receiver()
    app.state.webhook_client = httpx.AsyncClient(transport=httpx.MockTransport(r))
    yield r
    await app.state.webhook_client.aclose()
    app.state.webhook_client = None


async def member(anon, name='member'):
    r = await anon.post('/api/v1/auth/register', json={'username': name, 'password': 'member-pass'})
    return {'Authorization': f"Bearer {r.json()['access_token']}"}


async def test_crud_and_secret_shown_once(anon):
    h = await member(anon)
    r = await anon.post('/api/v1/me/webhooks', headers=h,
                        json={'url': PUBLIC, 'name': '我的 Bot', 'events': ['news_event.created']})
    assert r.status_code == 201, r.text
    created = r.json()
    assert created['secret'].startswith('whsec_') and created['events'] == ['news_event.created']
    listed = (await anon.get('/api/v1/me/webhooks', headers=h)).json()
    assert len(listed) == 1 and 'secret' not in listed[0] and created['secret'] not in json.dumps(listed)
    hid = created['id']
    r = await anon.patch(f'/api/v1/me/webhooks/{hid}', headers=h, json={'events': [], 'is_active': False})
    assert r.json()['events'] == [] and r.json()['is_active'] is False
    rotated = (await anon.post(f'/api/v1/me/webhooks/{hid}/rotate-secret', headers=h)).json()
    assert rotated['secret'] != created['secret']
    assert (await anon.delete(f'/api/v1/me/webhooks/{hid}', headers=h)).status_code == 204
    assert (await anon.get('/api/v1/me/webhooks', headers=h)).json() == []


async def test_validation_and_ownership(anon, monkeypatch):
    from src import settings
    assert (await anon.get('/api/v1/me/webhooks')).status_code == 401
    h1, h2 = await member(anon, 'one'), await member(anon, 'two')
    bad = [{'url': 'http://hooks.example.com/x'}, {'url': 'https://internal.example.com/x'},
           {'url': 'not a url'}, {'url': PUBLIC, 'events': ['nope']}, {'url': PUBLIC, 'events': ['ping']}]
    for body in bad:
        assert (await anon.post('/api/v1/me/webhooks', headers=h1, json=body)).status_code == 422, body
    hid = (await anon.post('/api/v1/me/webhooks', headers=h1, json={'url': PUBLIC})).json()['id']
    for method, path in [('patch', ''), ('delete', ''), ('post', '/test'), ('get', '/deliveries')]:
        kw = {'json': {}} if method == 'patch' else {}
        r = await getattr(anon, method)(f'/api/v1/me/webhooks/{hid}{path}', headers=h2, **kw)
        assert r.status_code == 404, (method, path)
    monkeypatch.setattr(settings, 'WEBHOOK_MAX_PER_USER', 1)
    assert (await anon.post('/api/v1/me/webhooks', headers=h1, json={'url': PUBLIC})).status_code == 409
    events = (await anon.get('/api/v1/me/webhooks/events', headers=h1)).json()
    assert {e['event'] for e in events} == {'announcement.created', 'news.created', 'institutional.changed',
                                           'corporate_action.created', 'news_event.created'}


async def test_test_ping_is_signed(anon, receiver):
    h = await member(anon)
    created = (await anon.post('/api/v1/me/webhooks', headers=h, json={'url': PUBLIC})).json()
    r = await anon.post(f"/api/v1/me/webhooks/{created['id']}/test", headers=h)
    assert r.status_code == 200 and r.json()['status'] == 'success' and r.json()['response_status'] == 200
    req = receiver.requests[0]
    assert str(req.url) == PUBLIC and req.headers['x-stockpulse-event'] == 'ping'
    body = req.content
    assert signing.verify(created['secret'], req.headers['x-stockpulse-timestamp'], body,
                          req.headers['x-stockpulse-signature'], tolerance=60) is None
    msg = json.loads(body)
    assert msg['event'] == 'ping' and msg['id'] == req.headers['x-stockpulse-delivery'] == r.json()['id']
    # 失敗的測試不影響 webhook 狀態
    receiver.status = 500
    r = await anon.post(f"/api/v1/me/webhooks/{created['id']}/test", headers=h)
    assert r.json()['status'] == 'failed' and r.json()['error'] == 'HTTP 500'
    hook = (await anon.get('/api/v1/me/webhooks', headers=h)).json()[0]
    assert hook['consecutive_failures'] == 0 and hook['is_active']
    deliveries = (await anon.get(f"/api/v1/me/webhooks/{created['id']}/deliveries", headers=h)).json()
    assert deliveries['total'] == 2 and [d['status'] for d in deliveries['items']] == ['failed', 'success']


async def _setup_hooks(anon):
    from src.db import SessionLocal
    from src.models import User
    h1, h2 = await member(anon, 'one'), await member(anon, 'two')
    all_events = (await anon.post('/api/v1/me/webhooks', headers=h1, json={'url': PUBLIC})).json()
    only_news = (await anon.post('/api/v1/me/webhooks', headers=h2,
                                 json={'url': PUBLIC + '/2', 'events': ['news_event.created']})).json()
    async with SessionLocal() as s:
        ids = {u.username: u.id for u in (await s.execute(select(User))).scalars()}
    return all_events, only_news, ids


async def _due(session_factory, **values):
    """把 pending 的 delivery 改成已到期（模擬時間經過）。"""
    from src.models import WebhookDelivery
    async with session_factory() as s:
        await s.execute(update(WebhookDelivery).where(WebhookDelivery.status == 'pending')
                        .values(next_attempt_at=datetime.now(UTC) - timedelta(seconds=1), **values))
        await s.commit()


async def test_dispatch_respects_events_and_users(anon, receiver):
    from src.db import SessionLocal
    from src.main import app
    from src.webhooks.outbound import dispatch, process_due
    all_events, only_news, ids = await _setup_hooks(anon)
    async with SessionLocal() as s:
        assert await dispatch(s, 'announcement.created', {'stock_id': '2330'}) == 1          # 只有訂閱全部的
        assert await dispatch(s, 'news_event.created', {'stock_id': '2330'}) == 2
        assert await dispatch(s, 'news_event.created', {'stock_id': '2317'}, user_ids=[ids['two']]) == 1
        assert await dispatch(s, 'news_event.created', {}, user_ids=[]) == 0
        await s.commit()
        with pytest.raises(ValueError):
            await dispatch(s, 'unknown.event', {})
    async with SessionLocal() as s:
        assert await process_due(s, app.state.webhook_client) == 4
    assert len(receiver.requests) == 4
    assert {r.headers['x-stockpulse-event'] for r in receiver.requests} == {'announcement.created', 'news_event.created'}
    for r in receiver.requests:                      # 每個 webhook 用自己的 secret 簽章
        secret = all_events['secret'] if str(r.url) == PUBLIC else only_news['secret']
        assert signing.verify(secret, r.headers['x-stockpulse-timestamp'], r.content,
                              r.headers['x-stockpulse-signature'], tolerance=60) is None
    async with SessionLocal() as s:                  # 已送出的不會再送
        assert await process_due(s, app.state.webhook_client) == 0


async def test_retry_backoff_then_give_up(anon, receiver):
    from src.db import SessionLocal
    from src.main import app
    from src.models import WebhookDelivery
    from src.webhooks.outbound import MAX_ATTEMPTS, RETRY_DELAYS, dispatch, process_due
    await _setup_hooks(anon)
    async with SessionLocal() as s:
        await dispatch(s, 'announcement.created', {'stock_id': '2330'})
        await s.commit()
    receiver.status = 503
    async with SessionLocal() as s:
        before = datetime.now(UTC)
        assert await process_due(s, app.state.webhook_client) == 1
        d = (await s.execute(select(WebhookDelivery))).scalar_one()
        assert d.status == 'pending' and d.attempts == 1 and d.error == 'HTTP 503'
        assert d.next_attempt_at >= before + timedelta(seconds=RETRY_DELAYS[0] - 1)
        assert await process_due(s, app.state.webhook_client) == 0          # 還沒到重試時間
    receiver.raise_timeout = True
    for _ in range(MAX_ATTEMPTS - 1):
        await _due(SessionLocal)
        async with SessionLocal() as s:
            await process_due(s, app.state.webhook_client)
    async with SessionLocal() as s:
        d = (await s.execute(select(WebhookDelivery))).scalar_one()
        assert d.status == 'failed' and d.attempts == MAX_ATTEMPTS and d.error == 'timeout'
    assert len(receiver.requests) == MAX_ATTEMPTS


async def test_recovers_after_success_and_auto_disables(anon, receiver, monkeypatch):
    from src import settings
    from src.db import SessionLocal
    from src.main import app
    from src.models import Webhook
    from src.webhooks.outbound import dispatch, process_due
    all_events, _, _ = await _setup_hooks(anon)
    monkeypatch.setattr(settings, 'WEBHOOK_DISABLE_AFTER_FAILURES', 3)
    receiver.status = 500
    async with SessionLocal() as s:
        for _ in range(3):
            await dispatch(s, 'announcement.created', {})
        await s.commit()
        await process_due(s, app.state.webhook_client)
    async with SessionLocal() as s:
        hook = await s.get(Webhook, all_events['id'])
        assert hook.is_active is False and '連續失敗 3 次' in hook.disabled_reason
        assert await dispatch(s, 'announcement.created', {}) == 0          # 停用後不再產生
    # 會員手動重新啟用：計數歸零
    r = await anon.post('/api/v1/auth/login', json={'username': 'one', 'password': 'member-pass'})
    h = {'Authorization': f"Bearer {r.json()['access_token']}"}
    r = await anon.patch(f"/api/v1/me/webhooks/{all_events['id']}", headers=h, json={'is_active': True})
    assert r.json()['is_active'] and r.json()['consecutive_failures'] == 0 and r.json()['disabled_reason'] is None


async def test_410_gone_disables_immediately(anon, receiver):
    from src.db import SessionLocal
    from src.main import app
    from src.models import Webhook, WebhookDelivery
    from src.webhooks.outbound import dispatch, process_due
    all_events, _, _ = await _setup_hooks(anon)
    receiver.status = 410
    async with SessionLocal() as s:
        await dispatch(s, 'announcement.created', {})
        await s.commit()
        await process_due(s, app.state.webhook_client)
    async with SessionLocal() as s:
        assert (await s.execute(select(WebhookDelivery))).scalar_one().status == 'failed'
        assert (await s.get(Webhook, all_events['id'])).is_active is False


async def test_url_rechecked_before_send(anon, receiver, monkeypatch):
    """建立時是公開 IP，之後 DNS 改指到內網：送出前擋下且不重試。"""
    from src.db import SessionLocal
    from src.main import app
    from src.models import WebhookDelivery
    from src.webhooks.outbound import dispatch, process_due
    await _setup_hooks(anon)
    async with SessionLocal() as s:
        await dispatch(s, 'announcement.created', {})
        await s.commit()

    async def rebound(host, port):
        return ['127.0.0.1']
    monkeypatch.setattr('src.webhooks.urls._resolve', rebound)
    async with SessionLocal() as s:
        await process_due(s, app.state.webhook_client)
        d = (await s.execute(select(WebhookDelivery))).scalar_one()
        assert d.status == 'failed' and d.error.startswith('unsafe_url')
    assert receiver.requests == []


async def test_test_ping_rate_limited(anon, receiver, monkeypatch):
    from src import settings
    monkeypatch.setattr(settings, 'WEBHOOK_TEST_PER_MINUTE', 2)
    h = await member(anon)
    hid = (await anon.post('/api/v1/me/webhooks', headers=h, json={'url': PUBLIC})).json()['id']
    for _ in range(2):
        assert (await anon.post(f'/api/v1/me/webhooks/{hid}/test', headers=h)).status_code == 200
    r = await anon.post(f'/api/v1/me/webhooks/{hid}/test', headers=h)
    assert r.status_code == 429 and '每分鐘最多 2 次' in r.json()['detail']
    assert len(receiver.requests) == 2


async def test_cleanup_removes_old_records(anon, client, monkeypatch):
    from src import settings
    from src.db import SessionLocal
    from src.models import InboundEvent, WebhookDelivery
    from src.webhooks.outbound import cleanup, dispatch
    await _setup_hooks(anon)
    src = (await client.post('/api/v1/admin/inbound-sources', json={'name': 'c1'})).json()
    old = datetime.now(UTC) - timedelta(days=40)
    async with SessionLocal() as s:
        for _ in range(3):
            await dispatch(s, 'announcement.created', {})
        await s.commit()
        rows = (await s.execute(select(WebhookDelivery).order_by(WebhookDelivery.id))).scalars().all()
        rows[0].status, rows[0].created_at = 'success', old       # 過期且已完成 → 刪
        rows[1].status, rows[1].created_at = 'pending', old       # 過期但還在重試 → 保留
        s.add(InboundEvent(id='ibe_old', source_id=src['id'], delivery_id='o', type='news.upsert',
                           status='processed', received_at=old))
        s.add(InboundEvent(id='ibe_new', source_id=src['id'], delivery_id='n', type='news.upsert',
                           status='processed'))
        await s.commit()
        assert await cleanup(s) == (1, 1)
        assert len((await s.execute(select(WebhookDelivery))).scalars().all()) == 2
        assert [e.id for e in (await s.execute(select(InboundEvent))).scalars()] == ['ibe_new']
        monkeypatch.setattr(settings, 'WEBHOOK_DELIVERY_RETENTION_DAYS', 0)
        monkeypatch.setattr(settings, 'INBOUND_EVENT_RETENTION_DAYS', 0)
        assert await cleanup(s) == (0, 0)
