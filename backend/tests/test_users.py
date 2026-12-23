"""管理後台使用者管理（整合測試，需 TEST_DATABASE_URL）。"""
from tests.conftest import ADMIN

API = '/api/v1'


async def register(anon, username, **extra):
    r = await anon.post(f'{API}/auth/register', json={'username': username, 'password': f'{username}-pass', **extra})
    assert r.status_code == 201, r.text
    return r.json()['user']['id'], {'Authorization': f"Bearer {r.json()['access_token']}"}


async def test_admin_only(anon):
    assert (await anon.get(f'{API}/admin/users')).status_code == 401
    _, h = await register(anon, 'member')
    assert (await anon.get(f'{API}/admin/users', headers=h)).status_code == 403
    assert (await anon.patch(f'{API}/admin/users/x', headers=h, json={})).status_code == 403


async def test_list_filter_and_counts(anon, client):
    uid, h = await register(anon, 'alice', email='alice@example.com', name='愛麗絲')
    await register(anon, 'bob')
    r = await client.get(f'{API}/admin/users')
    body = r.json()
    assert body['total'] == 3 and body['page'] == 1 and body['page_size'] == 50
    assert {u['username'] for u in body['items']} == {'admin', 'alice', 'bob'}
    assert 'password_hash' not in r.text
    assert [u['username'] for u in (await client.get(f'{API}/admin/users', params={'q': 'EXAMPLE'})).json()['items']] == ['alice']
    assert [u['username'] for u in (await client.get(f'{API}/admin/users', params={'q': '愛麗'})).json()['items']] == ['alice']
    assert [u['username'] for u in (await client.get(f'{API}/admin/users', params={'role': 'admin'})).json()['items']] == ['admin']
    page = (await client.get(f'{API}/admin/users', params={'page_size': 2, 'page': 2})).json()
    assert page['total'] == 3 and len(page['items']) == 1
    # 自選股 / webhook 數
    from src.db import SessionLocal
    from src.models import Stock, WatchlistItem
    async with SessionLocal() as s:
        s.add(Stock(symbol='2330', market='TWSE', name='台積電', short_name='台積電', kind='stock'))
        await s.flush()
        s.add(WatchlistItem(user_id=uid, symbol='2330'))
        await s.commit()
    alice = next(u for u in (await client.get(f'{API}/admin/users')).json()['items'] if u['username'] == 'alice')
    assert alice['watchlist_count'] == 1 and alice['webhook_count'] == 0


async def test_update_role_and_deactivate(anon, client):
    uid, h = await register(anon, 'carol')
    r = await client.patch(f'{API}/admin/users/{uid}', json={'role': 'operator', 'name': '卡蘿'})
    assert r.status_code == 200 and r.json()['role'] == 'operator' and r.json()['name'] == '卡蘿'
    assert (await anon.get(f'{API}/auth/me', headers=h)).json()['role'] == 'operator'   # 角色以資料庫為準
    r = await client.patch(f'{API}/admin/users/{uid}', json={'is_active': False})
    assert r.json()['is_active'] is False
    assert (await anon.get(f'{API}/auth/me', headers=h)).status_code == 401             # 停用立即登出
    assert (await anon.post(f'{API}/auth/login', json={'username': 'carol', 'password': 'carol-pass'})).status_code == 401
    await client.patch(f'{API}/admin/users/{uid}', json={'is_active': True})
    assert (await anon.post(f'{API}/auth/login', json={'username': 'carol', 'password': 'carol-pass'})).status_code == 200
    assert (await client.patch(f'{API}/admin/users/nope', json={})).status_code == 404
    assert (await client.patch(f'{API}/admin/users/{uid}', json={'role': 'root'})).status_code == 422


async def test_cannot_lock_out_admins(anon, client):
    me = (await client.get(f'{API}/auth/me')).json()['id']
    for body in ({'is_active': False}, {'role': 'viewer'}):
        r = await client.patch(f'{API}/admin/users/{me}', json=body)
        assert r.status_code == 409 and '自己' in r.json()['detail']
    # 第二個管理員可以被降級，但最後一個啟用中的管理員不行
    uid, h = await register(anon, 'dave')
    await client.patch(f'{API}/admin/users/{uid}', json={'role': 'admin'})
    assert (await client.patch(f'{API}/admin/users/{uid}', json={'role': 'viewer'})).status_code == 200
    await client.patch(f'{API}/admin/users/{uid}', json={'role': 'admin'})
    # dave 停用原本的 admin 後，dave 成為唯一管理員，不能再降級自己（也不能被降級）
    r = await anon.post(f'{API}/auth/login', json={'username': 'dave', 'password': 'dave-pass'})
    dh = {'Authorization': f"Bearer {r.json()['access_token']}"}
    assert (await anon.patch(f'{API}/admin/users/{me}', headers=dh, json={'is_active': False})).status_code == 200
    r = await anon.patch(f'{API}/admin/users/{uid}', headers=dh, json={'role': 'viewer'})
    assert r.status_code == 409


async def test_reset_password(anon, client):
    uid, h = await register(anon, 'erin')
    r = await client.post(f'{API}/admin/users/{uid}/reset-password', json={})
    temp = r.json()['temporary_password']
    assert r.status_code == 200 and len(temp) >= 12
    assert (await anon.get(f'{API}/auth/me', headers=h)).status_code == 401                 # 舊登入失效
    assert (await anon.post(f'{API}/auth/login', json={'username': 'erin', 'password': 'erin-pass'})).status_code == 401
    assert (await anon.post(f'{API}/auth/login', json={'username': 'erin', 'password': temp})).status_code == 200
    r = await client.post(f'{API}/admin/users/{uid}/reset-password', json={'new_password': 'chosen-pass'})
    assert r.json() == {'temporary_password': None}
    assert (await anon.post(f'{API}/auth/login', json={'username': 'erin', 'password': 'chosen-pass'})).status_code == 200
    assert (await client.post(f'{API}/admin/users/{uid}/reset-password', json={'new_password': 'short'})).status_code == 422
    me = (await client.get(f'{API}/auth/me')).json()['id']
    assert (await client.post(f'{API}/admin/users/{me}/reset-password', json={})).status_code == 409
    assert ADMIN['username'] == 'admin'
