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
    assert ok.status_code == 200 and ok.json()['user']['username'] == 'erin'
    assert (await anon.post('/api/v1/auth/login', json={'username': 'erin', 'password': 'erin-pass'})).status_code == 401
    assert (await anon.post('/api/v1/auth/login', json={'username': 'erin', 'password': 'new-erin-pass'})).status_code == 200
    # 改密碼前發出的 token（其他裝置）立即失效；回傳的新 token 可繼續使用
    assert (await anon.get('/api/v1/auth/me', headers=h)).status_code == 401
    assert (await anon.get('/api/v1/auth/me', headers=bearer(ok))).status_code == 200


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


async def test_login_throttled_after_repeated_failures(anon, monkeypatch):
    from src import settings
    monkeypatch.setattr(settings, 'AUTH_LOGIN_MAX_FAILURES', 3)
    bad = {'username': 'admin', 'password': 'wrong'}
    for _ in range(3):
        assert (await anon.post('/api/v1/auth/login', json=bad)).status_code == 401
    r = await anon.post('/api/v1/auth/login', json=bad)
    assert r.status_code == 429 and int(r.headers['retry-after']) > 0 and '分鐘後再試' in r.json()['detail']
    # 被鎖時即使密碼正確也拒絕（不做比對，避免被拿來確認密碼）
    assert (await anon.post('/api/v1/auth/login', json=ADMIN)).status_code == 429
    # 帳號大小寫 / 前後空白視為同一帳號
    assert (await anon.post('/api/v1/auth/login', json={**bad, 'username': ' ADMIN '})).status_code == 429


async def test_login_success_clears_failures(anon, monkeypatch):
    from src import settings
    monkeypatch.setattr(settings, 'AUTH_LOGIN_MAX_FAILURES', 3)
    bad = {'username': 'admin', 'password': 'wrong'}
    for _ in range(2):
        await anon.post('/api/v1/auth/login', json=bad)
    assert (await anon.post('/api/v1/auth/login', json=ADMIN)).status_code == 200
    for _ in range(2):                                  # 重新計算
        assert (await anon.post('/api/v1/auth/login', json=bad)).status_code == 401


async def test_ip_limit_across_accounts(anon, monkeypatch):
    from src import settings
    monkeypatch.setattr(settings, 'AUTH_LOGIN_IP_MAX_FAILURES', 4)
    for i in range(4):
        await anon.post('/api/v1/auth/login', json={'username': f'ghost{i}', 'password': 'x'})
    assert (await anon.post('/api/v1/auth/login', json={'username': 'ghost9', 'password': 'x'})).status_code == 429


async def test_register_limited_per_ip(anon, monkeypatch):
    from src import settings
    monkeypatch.setattr(settings, 'AUTH_REGISTER_PER_IP_PER_HOUR', 2)
    for i in range(2):
        r = await anon.post('/api/v1/auth/register', json={'username': f'user{i}', 'password': 'long-enough'})
        assert r.status_code == 201
    r = await anon.post('/api/v1/auth/register', json={'username': 'user9', 'password': 'long-enough'})
    assert r.status_code == 429


async def test_change_password_throttled(anon, monkeypatch):
    from src import settings
    monkeypatch.setattr(settings, 'AUTH_LOGIN_MAX_FAILURES', 2)
    r = await anon.post('/api/v1/auth/register', json={'username': 'gina', 'password': 'gina-pass'})
    h = bearer(r)
    body = {'old_password': 'wrong', 'new_password': 'new-gina-pass'}
    for _ in range(2):
        assert (await anon.post('/api/v1/auth/change-password', headers=h, json=body)).status_code == 400
    ok = {'old_password': 'gina-pass', 'new_password': 'new-gina-pass'}
    assert (await anon.post('/api/v1/auth/change-password', headers=h, json=ok)).status_code == 429


async def test_throttle_disabled_with_zero(anon, monkeypatch):
    from src import settings
    for k in ('AUTH_LOGIN_MAX_FAILURES', 'AUTH_LOGIN_IP_MAX_FAILURES', 'AUTH_LOGIN_ACCOUNT_MAX_FAILURES'):
        monkeypatch.setattr(settings, k, 0)
    for _ in range(30):
        assert (await anon.post('/api/v1/auth/login', json={'username': 'admin', 'password': 'x'})).status_code == 401
