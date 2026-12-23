"""FastAPI 進入點：uvicorn src.main:app"""
import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import Depends, FastAPI
from sqlalchemy import select

from src import settings
from src.api import auth, crawlers, documents, health, inbound, market, search, users, watchlist, webhooks
from src.api.deps import require_admin_or_api_key
from src.db import SessionLocal, engine
from src.embedding import build_provider
from src.market.fetcher import Fetcher
from src.market.scheduler import CrawlerScheduler
from src.models import Embedding
from src.webhooks.outbound import USER_AGENT, run_worker
from src.webhooks.transport import build_client

logging.basicConfig(level=settings.LOG_LEVEL, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


async def _check_model(provider) -> None:
    try:
        async with SessionLocal() as s:
            models = list((await s.execute(select(Embedding.model_name).distinct())).scalars())
    except Exception:  # noqa: BLE001 - DB 尚未就緒時由 /health 回報
        return
    other = [m for m in models if m != provider.model_name]
    if other:
        logger.warning('資料庫中有其他模型的向量 %s，目前設定為 %s；請執行 scripts/reembed.py',
                       other, provider.model_name)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.provider = build_provider()
    await _check_model(app.state.provider)
    app.state.fetcher = Fetcher()
    app.state.crawler_tasks = set()
    app.state.scheduler = None
    if settings.SCHEDULER_ENABLED:
        try:
            scheduler = CrawlerScheduler(app.state.fetcher)
            await scheduler.start()
            app.state.scheduler = scheduler
        except Exception:  # noqa: BLE001 - DB 尚未 migrate 時不擋啟動，由 /health 與日誌回報
            logger.exception('爬蟲排程啟動失敗')
    stop = asyncio.Event()
    app.state.webhook_client = build_client(USER_AGENT)   # worker 與測試推送共用（連線釘選檢查過的 IP）
    worker = (asyncio.create_task(run_worker(stop, app.state.webhook_client))
              if settings.WEBHOOK_WORKER_ENABLED else None)
    yield
    stop.set()
    if app.state.scheduler:
        app.state.scheduler.shutdown()
    for task in list(app.state.crawler_tasks):
        task.cancel()
    if worker:
        with suppress(asyncio.CancelledError):
            await asyncio.wait_for(worker, timeout=settings.WEBHOOK_TIMEOUT + 5)
    await app.state.webhook_client.aclose()
    await app.state.fetcher.aclose()
    await app.state.provider.aclose()
    await engine.dispose()


app = FastAPI(title='StockPulse API', version='0.1.0', lifespan=lifespan)
# 文件匯入 / 模板內建搜尋：只給管理員或內部腳本（X-API-Key）；公開的資料端點另外建立
admin_deps = [Depends(require_admin_or_api_key)]
app.include_router(auth.router, prefix='/api/v1')
app.include_router(documents.router, prefix='/api/v1', dependencies=admin_deps)
app.include_router(search.router, prefix='/api/v1', dependencies=admin_deps)
app.include_router(webhooks.router, prefix='/api/v1')
app.include_router(watchlist.router, prefix='/api/v1')
app.include_router(users.router, prefix='/api/v1')
app.include_router(inbound.router, prefix='/api/v1')
app.include_router(inbound.admin, prefix='/api/v1')
app.include_router(health.router, prefix='/api/v1')
app.include_router(market.router, prefix='/api/v1')
app.include_router(crawlers.router, prefix='/api/v1')
