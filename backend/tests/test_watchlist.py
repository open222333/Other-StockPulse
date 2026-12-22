"""自選股與追蹤通知（整合測試，需 TEST_DATABASE_URL）。"""
import json

import pytest
from sqlalchemy import select

from tests import fakes
from tests.test_market import API, run

PUBLIC = 'https://hooks.example.com/stockpulse'


@pytest.fixture(autouse=True)
def public_dns(monkeypatch):
    async def fake(host, port):
        return ['93.184.215.14']
    monkeypatch.setattr('src.webhooks.urls._resolve', fake)


async def member(anon, name='member'):
    r = await anon.post(f'{API}/auth/register', json={'username': name, 'password': 'member-pass'})
    return {'Authorization': f"Bearer {r.json()['access_token']}"}


async def test_watchlist_crud_and_order(anon, client, monkeypatch):
    from src import settings
    await run(client, 'stocks')
    await run(client, 'prices')
    assert (await anon.get(f'{API}/me/watchlist')).status_code == 401
    h = await member(anon)
    assert (await anon.get(f'{API}/me/watchlist', headers=h)).json() == []
    for s in ('2330', '6488', '1101'):
        r = await anon.put(f'{API}/me/watchlist/{s}', headers=h)
        assert r.status_code == 200, r.text
    items = r.json()
    assert [i['symbol'] for i in items] == ['2330', '6488', '1101']
    tsmc = items[0]
    assert tsmc['market'] == 'TWSE' and tsmc['short_name'] == '台積電' and tsmc['close'] == '612.0000'
    assert tsmc['change'] == '7.0000' and tsmc['change_percent'] == '1.16' and tsmc['trade_date'] == '2026-12-11'
    # 重複加入不變、小寫代號可用、不存在的股票 404
    assert [i['symbol'] for i in (await anon.put(f'{API}/me/watchlist/2330', headers=h)).json()] == ['2330', '6488', '1101']
    assert (await anon.put(f'{API}/me/watchlist/9999', headers=h)).status_code == 404
    assert (await anon.put(f'{API}/me/watchlist/abc', headers=h)).status_code == 422
    # 排序：未列出的接在後面
    r = await anon.put(f'{API}/me/watchlist', headers=h, json={'symbols': ['1101', 'nope']})
    assert [i['symbol'] for i in r.json()] == ['1101', '2330', '6488']
    r = await anon.delete(f'{API}/me/watchlist/2330', headers=h)
    assert [i['symbol'] for i in r.json()] == ['1101', '6488']
    assert (await anon.delete(f'{API}/me/watchlist/2330', headers=h)).status_code == 200
    # 每位會員各自獨立
    h2 = await member(anon, 'other')
    assert (await anon.get(f'{API}/me/watchlist', headers=h2)).json() == []
    # 上限
    monkeypatch.setattr(settings, 'WATCHLIST_MAX', 2)
    assert (await anon.put(f'{API}/me/watchlist/2330', headers=h)).status_code == 409


async def _deliveries(event=None):
    from src.db import SessionLocal
    from src.models import Webhook, WebhookDelivery
    async with SessionLocal() as s:
        q = select(WebhookDelivery, Webhook.user_id).join(Webhook, Webhook.id == WebhookDelivery.webhook_id)
        if event:
            q = q.where(WebhookDelivery.event == event)
        return (await s.execute(q.order_by(WebhookDelivery.created_at))).all()


async def test_notifications_only_for_watchers(anon, client):
    await run(client, 'stocks')
    await run(client, 'prices')
    h1, h2, h3 = await member(anon, 'one'), await member(anon, 'two'), await member(anon, 'three')
    await anon.put(f'{API}/me/watchlist/2330', headers=h1)
    await anon.put(f'{API}/me/watchlist/6488', headers=h2)
    await anon.put(f'{API}/me/watchlist/2330', headers=h3)       # three 追蹤但沒有 webhook
    for h in (h1, h2):
        assert (await anon.post(f'{API}/me/webhooks', headers=h, json={'url': PUBLIC})).status_code == 201

    await run(client, 'announcements')
    rows = await _deliveries('announcement.created')
    by_user = {}
    for d, uid in rows:
        by_user.setdefault(uid, []).append(d.payload['data'])
    assert len(rows) == 2
    datas = sorted((x for v in by_user.values() for x in v), key=lambda x: x['symbol'])
    assert [x['symbol'] for x in datas] == ['2330', '6488']
    assert datas[0]['name'] == '台積電' and datas[0]['announcement']['title'] == '本公司董事會決議股利分派'
    assert datas[0]['stock_url'] == '/stocks/2330'
    await run(client, 'announcements')                         # 重抓：已存在的公告不重送
    assert len(await _deliveries('announcement.created')) == 2

    await run(client, 'institutional')
    inst = [d.payload['data'] for d, _ in await _deliveries('institutional.changed')]
    assert sorted(x['symbol'] for x in inst) == ['2330', '6488']
    tsmc = next(x for x in inst if x['symbol'] == '2330')
    assert tsmc['total_net'] == 6250100 and tsmc['trade_date'] == '2026-12-11' and tsmc['unit'] == 'shares'
    await run(client, 'institutional')                         # 同日重抓不重送
    assert len(await _deliveries('institutional.changed')) == 2

    await run(client, 'corporate_actions')
    ca = [d.payload['data'] for d, _ in await _deliveries('corporate_action.created')]
    assert sorted(x['symbol'] for x in ca) == ['2330', '6488']
    assert next(x for x in ca if x['symbol'] == '2330')['cash_dividend'] == '5.00000000'
    await run(client, 'corporate_actions')
    assert len(await _deliveries('corporate_action.created')) == 2

    r = await client.patch(f'{API}/admin/crawlers/news', json={'config': {'feeds': [
        {'name': '財經', 'url': fakes.FEED_URL}]}})
    assert r.status_code == 200, r.text
    await run(client, 'news')
    news = [d.payload['data'] for d, _ in await _deliveries('news.created')]
    assert sorted(x['symbols'][0]['symbol'] for x in news) == ['2330', '6488']
    assert all(x['news']['url'].startswith('https://news.example.com/') for x in news)
    # 訂閱事件篩選：只訂公告的 webhook 不收新聞
    body = json.dumps([d.payload['event'] for d, _ in await _deliveries()])
    assert 'ping' not in body


async def test_event_filter_and_unwatch(anon, client):
    await run(client, 'stocks')
    h = await member(anon)
    await anon.put(f'{API}/me/watchlist/2330', headers=h)
    r = await anon.post(f'{API}/me/webhooks', headers=h, json={'url': PUBLIC, 'events': ['institutional.changed']})
    assert r.status_code == 201
    await run(client, 'announcements')
    assert await _deliveries() == []                            # 沒訂閱公告
    await anon.delete(f'{API}/me/watchlist/2330', headers=h)
    await run(client, 'institutional')
    assert await _deliveries() == []                            # 已移除自選股


async def test_inbound_news_triggers_notification(anon, client):
    from tests.test_inbound import signed
    await run(client, 'stocks')
    h = await member(anon)
    await anon.put(f'{API}/me/watchlist/1101', headers=h)
    await anon.post(f'{API}/me/webhooks', headers=h, json={'url': PUBLIC, 'events': ['news.created']})
    src = (await client.post(f'{API}/admin/inbound-sources', json={'name': 'my-crawler'})).json()
    news = {'type': 'news.upsert', 'data': {'url': 'https://n.example.com/1', 'title': '台泥減碳',
                                            'published_at': '2026-12-11T08:00:00+08:00'}}
    r = await anon.post(f"{API}/webhooks/inbound/{src['id']}", **signed(src['secret'], news, delivery='n1'))
    assert r.status_code == 200, r.text
    rows = await _deliveries('news.created')
    assert len(rows) == 1 and rows[0][0].payload['data']['symbols'][0]['symbol'] == '1101'


async def test_events_list_includes_new_events(anon):
    h = await member(anon)
    events = {e['event'] for e in (await anon.get(f'{API}/me/webhooks/events', headers=h)).json()}
    assert {'announcement.created', 'news.created', 'institutional.changed', 'corporate_action.created'} <= events
