"""台股資料：爬蟲工作 → 公開端點（整合測試，需 TEST_DATABASE_URL）。"""
from src.main import app
from src.market.fetcher import FetchError
from tests import fakes

API = '/api/v1'


async def run(client, name, expect='success'):
    r = await client.post(f'{API}/admin/crawlers/{name}/run?wait=true')
    assert r.status_code == 202, r.text
    runs = (await client.get(f'{API}/admin/crawlers/runs', params={'job': name})).json()
    last = runs['items'][0]
    assert last['id'] == r.json()['id'] and last['status'] == expect, last
    return last


async def load_all(client):
    for job in ('stocks', 'prices', 'corporate_actions', 'institutional', 'announcements'):
        await run(client, job)


async def test_crawler_admin_only(anon, client):
    assert (await anon.get(f'{API}/admin/crawlers')).status_code == 401
    r = await anon.post(f'{API}/auth/register', json={'username': 'member', 'password': 'member-pass'})
    h = {'Authorization': f"Bearer {r.json()['access_token']}"}
    assert (await anon.get(f'{API}/admin/crawlers', headers=h)).status_code == 403
    assert (await anon.post(f'{API}/admin/crawlers/prices/run', headers=h)).status_code == 403
    jobs = (await client.get(f'{API}/admin/crawlers')).json()
    assert [j['name'] for j in jobs] == ['stocks', 'prices', 'corporate_actions', 'institutional',
                                         'announcements', 'news']
    assert jobs[0]['last_run'] is None and jobs[0]['enabled'] is True


async def test_stocks_and_prices(anon, client):
    last = await run(client, 'stocks')
    assert last['rows'] == 4 and 'TPEX：2 家' in last['message']
    last = await run(client, 'prices')
    assert last['rows'] == 5          # 2330、1101、00401A（ETF 補建）、6488、8069；權證略過
    assert '2026-12-11' in last['message']

    r = await anon.get(f'{API}/stocks', params={'q': '台積'})
    assert r.status_code == 200 and r.headers['cache-control'].startswith('public, max-age=')
    body = r.json()
    assert body['total'] == 1 and body['page'] == 1 and body['page_size'] == 20
    assert body['items'][0] == {'symbol': '2330', 'market': 'TWSE', 'name': '台灣積體電路製造股份有限公司',
                                'short_name': '台積電', 'kind': 'stock', 'industry': '半導體業',
                                'listed_date': '1994-09-05', 'is_active': True}
    assert (await anon.get(f'{API}/stocks', params={'q': '64'})).json()['items'][0]['symbol'] == '6488'
    assert (await anon.get(f'{API}/stocks', params={'kind': 'etf'})).json()['items'][0]['symbol'] == '00401A'
    assert (await anon.get(f'{API}/stocks/2330')).json()['market'] == 'TWSE'
    assert (await anon.get(f'{API}/stocks/9999')).status_code == 404

    p = (await anon.get(f'{API}/stocks/2330/prices', params={'start': '2026-12-01', 'end': '2026-12-31'})).json()
    assert p['items'] == [{'trade_date': '2026-12-11', 'open': '610.0000', 'high': '615.0000', 'low': '605.0000',
                           'close': '612.0000', 'change': '7.0000', 'volume': 25000000,
                           'turnover': '15300000000', 'transactions': 45000}]
    assert (await anon.get(f'{API}/stocks/2330/prices', params={'start': '2026-12-31', 'end': '2026-12-01'})
            ).status_code == 422


async def test_batch_prices_for_pft(anon, client):
    await run(client, 'stocks')
    await run(client, 'prices')
    r = await anon.get(f'{API}/prices', params={'symbols': 'TWSE:2330,TPEX:6488,TWSE:6488,8069,TWSE:9999',
                                                'start': '2026-12-01', 'end': '2026-12-31'})
    body = r.json()
    assert r.status_code == 200, body
    assert [(i['symbol'], i['market'], i['close']) for i in body['items']] == [
        ('2330', 'TWSE', '612.0000'), ('6488', 'TPEX', '420.5000'), ('8069', 'TPEX', None)]
    # 金額欄位一律字串
    assert all(isinstance(i['turnover'], str) for i in body['items'])
    assert {s['symbol']: s['market'] for s in body['stocks']} == {'2330': 'TWSE', '6488': 'TPEX', '8069': 'TPEX'}
    assert body['missing'] == ['9999']
    for bad in ('', 'NYSE:2330', '23', ','.join(str(1000 + i) for i in range(101))):
        assert (await anon.get(f'{API}/prices', params={'symbols': bad})).status_code == 422, bad
    assert (await anon.get(f'{API}/prices', params={'symbols': '2330', 'start': '2024-01-01',
                                                    'end': '2026-01-01'})).status_code == 422


async def test_transfer_to_twse_keeps_symbol(anon, client):
    """轉上市：同代號出現在上市公司名單 → market 更新，網址與歷史行情不變。"""
    await run(client, 'stocks')
    await run(client, 'prices')
    app.state.fetcher.responses[fakes.jobs.STOCKS_URLS['TWSE']] = fakes.TWSE_COMPANIES + [
        {'公司代號': '6488', '公司名稱': '環球晶圓股份有限公司', '公司簡稱': '環球晶', '產業別': '24'}]
    await run(client, 'stocks')
    s = (await anon.get(f'{API}/stocks/6488')).json()
    assert s['market'] == 'TWSE' and s['listed_date'] == '2015-09-25'     # 上市資料沒有日期時保留原值
    body = (await anon.get(f'{API}/prices', params={'symbols': 'TPEX:6488', 'start': '2026-12-01',
                                                    'end': '2026-12-31'})).json()
    assert body['items'][0]['market'] == 'TPEX' and body['stocks'][0]['market'] == 'TWSE'


async def test_partial_failure_is_recorded(anon, client):
    await run(client, 'stocks')
    app.state.fetcher.responses[fakes.jobs.PRICES_URLS['TPEX']] = FetchError('HTTP 503（已重試 3 次）')
    last = await run(client, 'prices', expect='failed')
    assert last['rows'] == 3 and 'TPEX 失敗：HTTP 503' in last['message']
    # 上市仍寫入
    assert (await anon.get(f'{API}/stocks/2330/prices', params={'start': '2026-12-11', 'end': '2026-12-11'})
            ).json()['items'][0]['close'] == '612.0000'


async def test_corporate_actions_institutional_announcements(anon, client):
    await load_all(client)
    ca = (await anon.get(f'{API}/corporate-actions', params={'start': '2026-12-01', 'end': '2026-12-31'})).json()
    assert [(i['symbol'], i['ex_date'], i['cash_dividend']) for i in ca['items']] == [
        ('00401A', '2026-12-14', '0.13300000'), ('2330', '2026-12-18', '5.00000000'),
        ('6488', '2026-12-22', '4.50000000')]
    assert ca['items'][1]['name'] == '台積電' and ca['items'][1]['note'] == '除息'
    only = (await anon.get(f'{API}/corporate-actions', params={'symbol': '2330', 'start': '2026-12-01',
                                                               'end': '2026-12-31'})).json()
    assert only['total'] == 1

    # 預告表之後才補金額：空值不覆蓋已有金額
    app.state.fetcher.responses[fakes.jobs.EXRIGHTS_URLS['TWSE']] = [
        {**fakes.TWSE_EXRIGHTS[0], 'CashDividend': ''}]
    await run(client, 'corporate_actions')
    again = (await anon.get(f'{API}/corporate-actions', params={'symbol': '2330', 'start': '2026-12-01',
                                                                'end': '2026-12-31'})).json()
    assert again['items'][0]['cash_dividend'] == '5.00000000'

    inst = (await anon.get(f'{API}/institutional')).json()
    assert [(i['symbol'], i['total_net']) for i in inst['items']] == [('2330', 6250100), ('6488', 196000),
                                                                      ('1101', -1000)]
    assert inst['items'][0]['trade_date'] == '2026-12-11' and inst['items'][0]['name'] == '台積電'
    asc = (await anon.get(f'{API}/institutional', params={'sort': 'foreign_net', 'order': 'asc'})).json()
    assert asc['items'][0]['symbol'] == '1101'
    assert (await anon.get(f'{API}/institutional', params={'sort': 'nope'})).status_code == 422
    assert (await anon.get(f'{API}/institutional', params={'symbol': '6488'})).json()['items'][0]['foreign_net'] == 201000

    ann = (await anon.get(f'{API}/announcements')).json()
    assert [a['symbol'] for a in ann['items']] == ['2330', '6488']
    assert ann['items'][0]['published_at'] == '2026-12-12T12:18:43Z'
    # 重複執行不重複新增
    last = await run(client, 'announcements')
    assert last['rows'] == 0 and '新增 0 則' in last['message']
    assert (await anon.get(f'{API}/announcements', params={'symbol': '2330'})).json()['total'] == 1


async def test_market_overview(anon, client):
    empty = (await anon.get(f'{API}/market/overview')).json()
    assert empty['trade_date'] is None and empty['gainers'] == []
    await run(client, 'stocks')
    await run(client, 'prices')
    o = (await anon.get(f'{API}/market/overview')).json()
    assert o['trade_date'] == '2026-12-11'
    twse = next(m for m in o['markets'] if m['market'] == 'TWSE')
    assert (twse['up'], twse['down'], twse['unchanged']) == (1, 2, 0)   # 含 ETF
    assert [g['symbol'] for g in o['gainers']] == ['6488', '2330']        # 漲幅：5.5/415 > 7/605
    assert o['gainers'][0]['change_percent'] == '1.33'
    assert [x['symbol'] for x in o['losers']] == ['1101']                 # 不含 ETF
    assert o['most_active'][0]['symbol'] == '2330'


async def test_news_feeds(anon, client):
    await run(client, 'stocks')
    last = await run(client, 'news', expect='skipped')
    assert '未設定新聞來源' in last['message']
    r = await client.patch(f'{API}/admin/crawlers/news', json={'config': {'feeds': [{'name': 'x', 'url': 'nope'}]}})
    assert r.status_code == 422
    r = await client.patch(f'{API}/admin/crawlers/news',
                           json={'config': {'feeds': [{'name': '測試新聞', 'url': fakes.FEED_URL}]},
                                 'schedule': '*/10 * * * *'})
    assert r.status_code == 200 and r.json()['schedule'] == '*/10 * * * *'
    assert (await client.patch(f'{API}/admin/crawlers/news', json={'schedule': 'every minute'})).status_code == 422
    last = await run(client, 'news')
    assert last['rows'] == 2
    items = (await anon.get(f'{API}/news')).json()['items']
    assert {i['url']: i['symbols'] for i in items} == {'https://news.example.com/a/1': ['2330'],
                                                      'https://news.example.com/a/2': ['6488']}
    assert (await anon.get(f'{API}/news', params={'symbol': '6488'})).json()['total'] == 1
    assert (await run(client, 'news'))['rows'] == 0                        # 同網址只存一次


async def test_job_settings(client):
    r = await client.patch(f'{API}/admin/crawlers/prices', json={'enabled': False})
    assert r.json()['enabled'] is False
    r = await client.patch(f'{API}/admin/crawlers/prices', json={'config': {'urls': {'TWSE': 'http://insecure'}}})
    assert r.status_code == 422
    assert (await client.patch(f'{API}/admin/crawlers/nope', json={'enabled': False})).status_code == 404
    jobs = {j['name']: j for j in (await client.get(f'{API}/admin/crawlers')).json()}
    assert jobs['prices']['enabled'] is False


async def test_rate_limit(anon, monkeypatch):
    from src import settings
    monkeypatch.setattr(settings, 'PUBLIC_RATE_LIMIT_PER_MINUTE', 3)
    monkeypatch.setattr(settings, 'API_KEY', 'k-123')
    for _ in range(3):
        assert (await anon.get(f'{API}/stocks')).status_code == 200
    r = await anon.get(f'{API}/stocks')
    assert r.status_code == 429 and int(r.headers['retry-after']) >= 1
    assert (await anon.get(f'{API}/stocks', headers={'X-API-Key': 'k-123'})).status_code == 200


async def test_inbound_market_types(client):
    from tests.test_inbound import make_source, signed
    await run(client, 'stocks')
    src = await make_source(client)
    url = f"{API}/webhooks/inbound/{src['id']}"
    news = {'type': 'news.upsert', 'data': {'url': 'https://n.example.com/1', 'title': '台泥減碳',
                                            'summary': '摘要', 'published_at': '2026-12-11T09:00:00+08:00'}}
    r = await client.post(url, **signed(src['secret'], news, delivery='n1'))
    assert r.status_code == 200 and r.json()['result']['created'] is True
    item = (await client.get(f'{API}/news')).json()['items'][0]
    assert item['symbols'] == ['1101'] and item['source'] == 'inbound:my-crawler'

    ca = {'type': 'corporate_action.upsert',
          'data': {'symbol': '2330', 'action_type': 'split', 'ex_date': '2027-01-05', 'ratio': '4'}}
    r = await client.post(url, **signed(src['secret'], ca, delivery='c1'))
    assert r.status_code == 200, r.text
    rows = (await client.get(f'{API}/corporate-actions', params={'type': 'split', 'start': '2027-01-01',
                                                                 'end': '2027-01-31'})).json()['items']
    assert rows[0]['ratio'] == '4.00000000' and rows[0]['market'] == 'TWSE'
    bad = {'type': 'corporate_action.upsert', 'data': {'symbol': '2330', 'action_type': 'split',
                                                       'ex_date': '2027-01-05'}}
    assert (await client.post(url, **signed(src['secret'], bad, delivery='c2'))).status_code == 422

    ann = {'type': 'announcement.upsert', 'data': {'external_id': 'a-1', 'symbol': '2330', 'title': '自訂公告',
                                                   'published_at': '2026-12-11T01:00:00Z'}}
    assert (await client.post(url, **signed(src['secret'], ann, delivery='a1'))).json()['result']['created'] is True


async def test_scheduler_follows_settings(client):
    from src.market.scheduler import CrawlerScheduler
    sched = CrawlerScheduler(fakes.FakeFetcher())
    await sched.start()
    app.state.scheduler = sched
    try:
        assert sched.next_run('prices') is not None and sched.next_run('news') is not None
        jobs = {j['name']: j for j in (await client.get(f'{API}/admin/crawlers')).json()}
        assert jobs['prices']['next_run_at'] is not None
        r = await client.patch(f'{API}/admin/crawlers/prices', json={'enabled': False})
        assert r.json()['next_run_at'] is None and sched.next_run('prices') is None
        await client.patch(f'{API}/admin/crawlers/prices', json={'enabled': True, 'schedule': '0 9 * * 1-5'})
        nxt = sched.next_run('prices')
        assert (nxt.hour, nxt.minute, str(nxt.tzinfo)) == (9, 0, 'Asia/Taipei')
    finally:
        sched.shutdown()
        app.state.scheduler = None


async def test_read_only_api_key(anon, client, monkeypatch):
    from src import settings
    await run(client, 'stocks')
    monkeypatch.setattr(settings, 'PUBLIC_RATE_LIMIT_PER_MINUTE', 2)
    monkeypatch.setattr(settings, 'PUBLIC_API_KEYS', ['pft:read-key', 'other'])
    for _ in range(2):
        assert (await anon.get(f'{API}/stocks')).status_code == 200
    assert (await anon.get(f'{API}/stocks')).status_code == 429
    assert (await anon.get(f'{API}/stocks', headers={'X-API-Key': 'wrong'})).status_code == 429
    for _ in range(5):                                   # 唯讀金鑰不受速率限制
        assert (await anon.get(f'{API}/stocks', headers={'X-API-Key': 'pft:read-key'})).status_code == 200
    # 唯讀金鑰不能呼叫管理 / 匯入端點
    r = await anon.get(f'{API}/documents', headers={'X-API-Key': 'pft:read-key'})
    assert r.status_code == 401
    r = await anon.get(f'{API}/admin/crawlers', headers={'X-API-Key': 'pft:read-key'})
    assert r.status_code == 401
