"""整合測試需要 PostgreSQL + pgvector。

TEST_DATABASE_URL=postgresql+asyncpg://postgres:postgres@localhost:5432/stockpulse_test pytest
未設定時只跑單元測試；測試會清空該資料庫的 public schema。
"""
import os

TEST_DB = os.environ.get('TEST_DATABASE_URL', '')
os.environ['EMBEDDING_PROVIDER'] = 'hash'
os.environ['EMBEDDING_DIM'] = '64'
os.environ['WEBHOOK_WORKER_ENABLED'] = 'false'
os.environ['SCHEDULER_ENABLED'] = 'false'
os.environ['CRAWLER_RESPECT_ROBOTS'] = 'false'
os.environ.setdefault('CHUNK_SIZE', '120')
os.environ.setdefault('CHUNK_OVERLAP', '20')
if TEST_DB:
    os.environ['DATABASE_URL'] = TEST_DB

import pytest  # noqa: E402


@pytest.fixture(scope='session')
async def migrated():
    if not TEST_DB:
        pytest.skip('未設定 TEST_DATABASE_URL，略過資料庫整合測試')
    import asyncio

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from src.db import engine
    async with engine.begin() as conn:
        await conn.execute(text('DROP SCHEMA public CASCADE'))
        await conn.execute(text('CREATE SCHEMA public'))
    cfg = Config(os.path.join(os.path.dirname(__file__), '..', 'alembic.ini'))
    await asyncio.to_thread(command.upgrade, cfg, 'head')
    yield


ADMIN = {'username': 'admin', 'password': 'admin-pass-123'}


@pytest.fixture
async def anon(migrated):
    """未登入的 client；每個測試前清空資料並建立一個管理員帳號（ADMIN）。"""
    import httpx
    from sqlalchemy import text

    from src.auth import hash_password
    from src.db import SessionLocal, engine
    from src.embedding import build_provider
    from src.main import app
    from src.models import User
    async with engine.begin() as conn:
        await conn.execute(text('TRUNCATE documents, users, inbound_sources, stocks, announcements, news_items, '
                                'crawler_jobs, crawler_runs, watchlist_items CASCADE'))
    async with SessionLocal() as s:
        s.add(User(username=ADMIN['username'], name='管理員', role='admin',
                   password_hash=hash_password(ADMIN['password'])))
        await s.commit()
    app.state.provider = build_provider()
    from src.api import public, throttle
    from tests.fakes import FakeFetcher
    public.reset()
    throttle.reset()
    app.state.fetcher = FakeFetcher()
    app.state.crawler_tasks = set()
    app.state.scheduler = None
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
        yield c


@pytest.fixture
async def client(anon):
    """以管理員登入的 client（管理 / 匯入端點用）。"""
    import httpx

    from src.main import app
    r = await anon.post('/api/v1/auth/login', json=ADMIN)
    assert r.status_code == 200, r.text
    headers = {'Authorization': f"Bearer {r.json()['access_token']}"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test',
                                 headers=headers) as c:     # 與 anon 分開，anon 仍是未登入
        yield c
