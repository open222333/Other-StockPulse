"""會員登入（整合測試，需 TEST_DATABASE_URL）。"""
from tests.conftest import ADMIN


def bearer(r) -> dict:
    return {'Authorization': f"Bearer {r.json()['access_token']}"}


async def test_login_returns_session_for_frontend(anon):
    r = await anon.post('/api/v1/auth/login', json=ADMIN)
    assert r.status_code == 200
    body = r.json()
    # 前端 adapters.ts toSession：access_token + user{id, username, name, role}
    assert body['access_token'] and body['token_type'] == 'bearer' and body['expires_in'] > 0
    assert body['user'] == {'id': body['user']['id'], 'username': 'admin', 'name': '管理員',
                            'email': None, 'role': 'admin'}
    assert 'password_hash' not in r.text
    me = await anon.get('/api/v1/auth/me', headers=bearer(r))
    assert me.status_code == 200 and me.json()['role'] == 'admin'


async def test_login_failures_are_indistinguishable(anon):
    wrong_pw = await anon.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'nope'})
    no_user = await anon.post('/api/v1/auth/login', json={'username': 'ghost', 'password': 'nope'})
    assert wrong_pw.status_code == no_user.status_code == 401
    assert wrong_pw.json() == no_user.json() == {'detail': '帳號或密碼錯誤'}


async def test_me_requires_valid_token(anon):
    assert (await anon.get('/api/v1/auth/me')).status_code == 401
    r = await anon.get('/api/v1/auth/me', headers={'Authorization': 'Bearer not-a-token'})
    assert r.status_code == 401 and r.headers['www-authenticate'] == 'Bearer'


async def test_register_creates_viewer_and_logs_in(anon):
    r = await anon.post('/api/v1/auth/register', json={
        'username': 'Alice', 'password': 'alice-pass', 'email': 'Alice@Example.com', 'role': 'admin'})
    assert r.status_code == 201, r.text
    user = r.json()['user']
    assert user['role'] == 'viewer'                 # 不能自己指定角色
    assert user['email'] == 'alice@example.com' and user['name'] == 'Alice'
    assert (await anon.get('/api/v1/auth/me', headers=bearer(r))).json()['username'] == 'Alice'
    # 帳號不分大小寫、可用 Email 登入
    for name in ('alice', 'ALICE@example.com'):
        r = await anon.post('/api/v1/auth/login', json={'username': name, 'password': 'alice-pass'})
        assert r.status_code == 200, name


async def test_register_rejects_duplicates_and_bad_input(anon):
    ok = {'username': 'bob', 'password': 'bob-pass-1', 'email': 'bob@example.com'}
    assert (await anon.post('/api/v1/auth/register', json=ok)).status_code == 201
    assert (await anon.post('/api/v1/auth/register', json={**ok, 'email': None, 'username': 'BOB'})).status_code == 409
    assert (await anon.post('/api/v1/auth/register', json={**ok, 'username': 'bob2'})).status_code == 409  # Email 重複
    assert (await anon.post('/api/v1/auth/register', json={'username': 'carol', 'password': 'short'})).status_code == 422
    assert (await anon.post('/api/v1/auth/register', json={'username': 'a b', 'password': 'long-enough'})).status_code == 422


async def test_registration_can_be_disabled(anon, monkeypatch):
    from src import settings
    monkeypatch.setattr(settings, 'ALLOW_REGISTRATION', False)
    r = await anon.post('/api/v1/auth/register', json={'username': 'dave', 'password': 'dave-pass'})
    assert r.status_code == 403


async def test_change_password(anon):
    r = await anon.post('/api/v1/auth/register', json={'username': 'erin', 'password': 'erin-pass'})
    h = bearer(r)
    bad = await anon.post('/api/v1/auth/change-password', headers=h,
                          json={'old_password': 'wrong', 'new_password': 'new-erin-pass'})
    assert bad.status_code == 400
    ok = await anon.post('/api/v1/auth/change-password', headers=h,
                         json={'old_password': 'erin-pass', 'new_password': 'new-erin-pass'})
    assert ok.status_code == 204
    assert (await anon.post('/api/v1/auth/login', json={'username': 'erin', 'password': 'erin-pass'})).status_code == 401
    assert (await anon.post('/api/v1/auth/login', json={'username': 'erin', 'password': 'new-erin-pass'})).status_code == 200


async def test_deactivated_user_is_logged_out(anon):
    from sqlalchemy import update

    from src.db import SessionLocal
    from src.models import User
    r = await anon.post('/api/v1/auth/register', json={'username': 'frank', 'password': 'frank-pass'})
    h = bearer(r)
    async with SessionLocal() as s:
        await s.execute(update(User).where(User.username == 'frank').values(is_active=False))
        await s.commit()
    assert (await anon.get('/api/v1/auth/me', headers=h)).status_code == 401
    assert (await anon.post('/api/v1/auth/login', json={'username': 'frank', 'password': 'frank-pass'})).status_code == 401
