"""外部推送（整合測試，需 TEST_DATABASE_URL）。"""
import json
import time

from src.webhooks import signing


async def make_source(client, **body):
    r = await client.post('/api/v1/admin/inbound-sources', json={'name': 'my-crawler', **body})
    assert r.status_code == 201, r.text
    return r.json()


def signed(secret, msg, delivery='d-1', ts=None, raw=None):
    body = raw if raw is not None else json.dumps(msg, ensure_ascii=False).encode()
    ts = ts or int(time.time())
    return {'content': body, 'headers': {
        'Content-Type': 'application/json',
        signing.HEADER_DELIVERY: delivery,
        signing.HEADER_TIMESTAMP: str(ts),
        signing.HEADER_SIGNATURE: signing.sign(secret, ts, body),
    }}


DOC = {'type': 'document.upsert',
       'data': {'external_id': 'news-001', 'title': '台積電法說會', 'content': '台積電公布第三季營收。'}}


async def test_admin_only(anon, client):
    assert (await anon.get('/api/v1/admin/inbound-sources')).status_code == 401
    r = await anon.post('/api/v1/auth/register', json={'username': 'member', 'password': 'member-pass'})
    h = {'Authorization': f"Bearer {r.json()['access_token']}"}
    assert (await anon.get('/api/v1/admin/inbound-sources', headers=h)).status_code == 403
    src = await make_source(client)
    assert src['secret'].startswith('whsec_') and src['endpoint'] == f"/api/v1/webhooks/inbound/{src['id']}"
    listed = (await client.get('/api/v1/admin/inbound-sources')).json()
    assert listed['total'] == 1 and 'secret' not in listed['items'][0]
    assert (await client.post('/api/v1/admin/inbound-sources', json={'name': 'my-crawler'})).status_code == 409
    assert (await client.post('/api/v1/admin/inbound-sources',
                              json={'name': 'x2', 'allowed_types': ['nope']})).status_code == 422
    types = (await client.get('/api/v1/admin/inbound-sources/types')).json()
    assert [t['type'] for t in types] == ['document.upsert', 'news.upsert', 'announcement.upsert',
                                         'corporate_action.upsert']


async def test_receive_document_and_dedupe(anon, client):
    src = await make_source(client)
    url = f"/api/v1/webhooks/inbound/{src['id']}"
    r = await anon.post(url, **signed(src['secret'], DOC))       # 推送端不需登入，靠簽章
    assert r.status_code == 200, r.text
    first = r.json()
    assert first['status'] == 'processed' and first['duplicate'] is False and first['result']['replaced'] is False
    # 同一個 delivery id 重送：不重複處理
    r = await anon.post(url, **signed(src['secret'], DOC))
    assert r.json()['duplicate'] is True and r.json()['result'] == first['result']
    # 同一個 external_id 新的推送：覆蓋
    r = await anon.post(url, **signed(src['secret'], {**DOC, 'data': {**DOC['data'], 'content': '更新內容'}},
                                     delivery='d-2'))
    assert r.json()['result']['replaced'] is True
    docs = (await client.get('/api/v1/documents', params={'source': 'inbound:my-crawler'})).json()
    assert docs['total'] == 1 and docs['items'][0]['metadata']['external_id'] == 'news-001'
    events = (await client.get(f"/api/v1/admin/inbound-sources/{src['id']}/events")).json()
    assert events['total'] == 2 and [e['delivery_id'] for e in events['items']] == ['d-2', 'd-1']


async def test_rejects_bad_requests(anon, client, monkeypatch):
    from src import settings
    src = await make_source(client, allowed_types=['document.upsert'])
    url = f"/api/v1/webhooks/inbound/{src['id']}"
    good = signed(src['secret'], DOC)
    cases = [
        ({**good, 'headers': {**good['headers'], signing.HEADER_SIGNATURE: 'sha256=' + '0' * 64}}, 401),
        (signed('whsec_wrong', DOC), 401),
        (signed(src['secret'], DOC, ts=int(time.time()) - 3600), 401),            # 過期（防重放）
        ({**good, 'headers': {k: v for k, v in good['headers'].items() if k != signing.HEADER_SIGNATURE}}, 401),
        ({**good, 'headers': {**good['headers'], signing.HEADER_DELIVERY: ''}}, 400),
        (signed(src['secret'], None, raw=b'not json'), 400),
        (signed(src['secret'], {'type': 'document.upsert'}), 422),
        (signed(src['secret'], {'type': 'unknown', 'data': {}}), 422),
        (signed(src['secret'], {'type': 'document.upsert', 'data': {'external_id': 'x'}}), 422),  # 缺 content
    ]
    for kw, code in cases:
        r = await anon.post(url, **kw)
        assert r.status_code == code, (code, r.text)
    assert (await anon.post('/api/v1/webhooks/inbound/src_doesnotexist', **good)).status_code == 401
    monkeypatch.setattr(settings, 'INBOUND_MAX_BODY_BYTES', 50)
    assert (await anon.post(url, **good)).status_code == 413
    monkeypatch.setattr(settings, 'INBOUND_MAX_BODY_BYTES', 1_000_000)
    # 停用後拒收；重設 secret 後舊的失效
    await client.patch(f"/api/v1/admin/inbound-sources/{src['id']}", json={'is_active': False})
    assert (await anon.post(url, **signed(src['secret'], DOC, delivery='z'))).status_code == 401
    await client.patch(f"/api/v1/admin/inbound-sources/{src['id']}", json={'is_active': True})
    new = (await client.post(f"/api/v1/admin/inbound-sources/{src['id']}/rotate-secret")).json()['secret']
    assert (await anon.post(url, **signed(src['secret'], DOC, delivery='z'))).status_code == 401
    assert (await anon.post(url, **signed(new, DOC, delivery='z'))).status_code == 200


async def test_allowed_types_enforced(anon, client):
    from src.webhooks import inbound

    async def fake(session, provider, source, data):
        return {'ok': True}
    inbound.HANDLERS['test.other'] = (fake, '測試')
    try:
        src = await make_source(client, allowed_types=['document.upsert'])
        r = await anon.post(f"/api/v1/webhooks/inbound/{src['id']}",
                            **signed(src['secret'], {'type': 'test.other', 'data': {}}))
        assert r.status_code == 403
    finally:
        del inbound.HANDLERS['test.other']


async def test_failed_delivery_can_be_retried(anon, client):
    from src.webhooks import inbound
    calls = {'n': 0}

    async def flaky(session, provider, source, data):
        calls['n'] += 1
        if calls['n'] == 1:
            raise RuntimeError('embedding down')
        return {'ok': True}
    inbound.HANDLERS['test.flaky'] = (flaky, '測試')
    try:
        src = await make_source(client)
        url = f"/api/v1/webhooks/inbound/{src['id']}"
        msg = {'type': 'test.flaky', 'data': {}}
        r = await anon.post(url, **signed(src['secret'], msg, delivery='retry-1'))
        assert r.status_code == 503 and r.json()['status'] == 'failed'
        r = await anon.post(url, **signed(src['secret'], msg, delivery='retry-1'))   # 同一個 id 重送
        assert r.status_code == 200 and r.json()['status'] == 'processed' and calls['n'] == 2
    finally:
        del inbound.HANDLERS['test.flaky']
