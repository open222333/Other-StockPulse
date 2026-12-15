"""排程工作：每個工作抓一種資料（上市、上櫃各自處理，一邊失敗不影響另一邊），結果寫入 crawler_runs。

新增工作：寫一個 async def xxx(session, fetcher, config) -> JobResult，加到 JOBS。
config 存在 crawler_jobs.config（管理後台可改），預設值在 Job.default_config；官方改網址時改 urls 即可。
"""
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from src import settings
from src.db import SessionLocal, engine
from src.market import importers, sources
from src.market.parse import TAIPEI
from src.models import CrawlerJob, CrawlerRun, new_id

logger = logging.getLogger(__name__)


@dataclass
class JobResult:
    rows: int = 0
    messages: list[str] = field(default_factory=list)
    failed: bool = False
    skipped: bool = False


@dataclass
class Job:
    name: str
    title: str
    description: str
    schedule: str                       # cron（台北時間）
    run: Callable[[AsyncSession, object, dict], Awaitable[JobResult]]
    default_config: dict = field(default_factory=dict)


async def _part(session: AsyncSession, result: JobResult, label: str, coro_fn) -> None:
    """一個市場 / 來源一段；失敗只回滾這一段（savepoint）。coro_fn() 回傳 (筆數, 說明)。"""
    try:
        async with session.begin_nested():
            rows, note = await coro_fn()
        result.rows += rows
        result.messages.append(f'{label}：{note}')
    except Exception as e:  # noqa: BLE001 - 記錄到執行紀錄，讓後台看得到
        logger.warning('爬蟲 %s 失敗：%s', label, e, exc_info=not isinstance(e, ValueError))
        result.failed = True
        result.messages.append(f'{label} 失敗：{e}')


def _urls(config: dict, defaults: dict) -> dict:
    return {**defaults, **(config.get('urls') or {})}


# ── 股票主檔 ──
STOCKS_URLS = {'TWSE': 'https://openapi.twse.com.tw/v1/opendata/t187ap03_L',
               'TPEX': 'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O'}


async def run_stocks(session, fetcher, config) -> JobResult:
    result = JobResult()
    urls = _urls(config, STOCKS_URLS)
    for market in ('TPEX', 'TWSE'):                  # 上市最後處理：轉上市的代號以上市為準
        async def go(market=market):
            records = sources.parse_companies(await fetcher.get_json(urls[market]), market)
            if not records:
                raise ValueError('沒有資料')
            return await importers.upsert_stocks(session, records), f'{len(records)} 家'
        await _part(session, result, market, go)
    return result


# ── 每日收盤價 ──
PRICES_URLS = {'TWSE': 'https://openapi.twse.com.tw/v1/exchangeReport/STOCK_DAY_ALL',
               'TPEX': 'https://www.tpex.org.tw/openapi/v1/tpex_mainboard_daily_close_quotes'}


async def run_prices(session, fetcher, config) -> JobResult:
    result = JobResult()
    urls = _urls(config, PRICES_URLS)
    for market in ('TWSE', 'TPEX'):
        async def go(market=market):
            trade_date, records = sources.parse_quotes(await fetcher.get_json(urls[market]), market)
            if trade_date is None:
                return 0, '沒有資料（非交易日或尚未更新）'
            n = await importers.upsert_prices(session, market, trade_date, records)
            return n, f'{trade_date} 共 {n} 檔'
        await _part(session, result, market, go)
    return result


# ── 除權除息預告 ──
EXRIGHTS_URLS = {'TWSE': 'https://openapi.twse.com.tw/v1/exchangeReport/TWT48U_ALL',
                 'TPEX': 'https://www.tpex.org.tw/openapi/v1/tpex_exright_prepost'}


async def run_corporate_actions(session, fetcher, config) -> JobResult:
    result = JobResult()
    urls = _urls(config, EXRIGHTS_URLS)
    for market in ('TWSE', 'TPEX'):
        async def go(market=market):
            records = sources.parse_exrights(await fetcher.get_json(urls[market]))
            n = await importers.upsert_corporate_actions(session, market, records, source=f'{market.lower()}_exright')
            return n, f'{n} 筆'
        await _part(session, result, market, go)
    return result


# ── 三大法人 ──
INSTITUTIONAL_URLS = {'TWSE': 'https://www.twse.com.tw/rwd/zh/fund/T86',
                      'TPEX': 'https://www.tpex.org.tw/openapi/v1/tpex_3insti_daily_trading'}


async def run_institutional(session, fetcher, config) -> JobResult:
    result = JobResult()
    urls = _urls(config, INSTITUTIONAL_URLS)
    today = datetime.now(TAIPEI).date()

    async def twse():
        payload = await fetcher.get_json(urls['TWSE'], params={
            'date': today.strftime('%Y%m%d'), 'selectType': 'ALLBUT0999', 'response': 'json'})
        trade_date, records = sources.parse_twse_t86(payload)
        if trade_date is None:
            return 0, f'{today} 沒有資料（非交易日或尚未公布）'
        n = await importers.upsert_institutional(session, 'TWSE', trade_date, records)
        return n, f'{trade_date} 共 {n} 檔'

    async def tpex():
        trade_date, records = sources.parse_tpex_3insti(await fetcher.get_json(urls['TPEX']))
        if trade_date is None:
            return 0, '沒有資料（非交易日或尚未公布）'
        n = await importers.upsert_institutional(session, 'TPEX', trade_date, records)
        return n, f'{trade_date} 共 {n} 檔'

    await _part(session, result, 'TWSE', twse)
    await _part(session, result, 'TPEX', tpex)
    return result


# ── 重大訊息 ──
ANNOUNCEMENT_URLS = {'TWSE': 'https://openapi.twse.com.tw/v1/opendata/t187ap04_L',
                     'TPEX': 'https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap04_O'}


async def run_announcements(session, fetcher, config) -> JobResult:
    result = JobResult()
    urls = _urls(config, ANNOUNCEMENT_URLS)
    for market in ('TWSE', 'TPEX'):
        async def go(market=market):
            records = sources.parse_announcements(await fetcher.get_json(urls[market]), f'{market.lower()}_mops')
            created = await importers.insert_announcements(session, records)
            return len(created), f'新增 {len(created)} 則（來源 {len(records)} 則）'
        await _part(session, result, market, go)
    return result


# ── 新聞（RSS / Atom）──
async def run_news(session, fetcher, config) -> JobResult:
    result = JobResult()
    feeds = config.get('feeds') or []
    if not feeds:
        result.skipped = True
        result.messages.append('未設定新聞來源（管理後台 → 爬蟲 → 新聞 → 新增 RSS 來源）')
        return result
    limit = int(config.get('summary_limit') or 300)
    for feed in feeds:
        async def go(feed=feed):
            records = sources.parse_feed(await fetcher.get_bytes(feed['url']), feed['name'], limit)
            created = await importers.insert_news(session, records)
            return len(created), f'新增 {len(created)} 則（來源 {len(records)} 則）'
        await _part(session, result, feed['name'], go)
    return result


JOBS: dict[str, Job] = {j.name: j for j in [
    Job('stocks', '股票主檔', '上市、上櫃公司基本資料（證交所、櫃買 OpenAPI）', '20 7 * * 1-5', run_stocks,
        {'urls': STOCKS_URLS}),
    Job('prices', '每日收盤價', '上市、上櫃每日收盤行情（證交所、櫃買 OpenAPI，只提供最新交易日）',
        '40 14,15,17 * * 1-5', run_prices, {'urls': PRICES_URLS}),
    Job('corporate_actions', '除權除息', '除權除息預告表（證交所、櫃買 OpenAPI）', '10 18 * * 1-5',
        run_corporate_actions, {'urls': EXRIGHTS_URLS}),
    Job('institutional', '三大法人', '三大法人買賣超（證交所 T86、櫃買 OpenAPI）', '50 16,18 * * 1-5',
        run_institutional, {'urls': INSTITUTIONAL_URLS}),
    Job('announcements', '重大訊息', '上市、上櫃公司重大訊息（公開資訊觀測站，經證交所、櫃買 OpenAPI）',
        '*/30 7-22 * * *', run_announcements, {'urls': ANNOUNCEMENT_URLS}),
    Job('news', '新聞', '新聞 RSS / Atom（只存標題、摘要、連結與時間）', '*/20 6-23 * * *', run_news,
        {'feeds': [], 'summary_limit': 300}),
]}


async def ensure_jobs(session: AsyncSession) -> None:
    """建立尚未存在的工作設定（已存在的保留管理員的設定）。"""
    existing = set((await session.execute(text('SELECT name FROM crawler_jobs'))).scalars())
    for job in JOBS.values():
        if job.name not in existing:
            session.add(CrawlerJob(name=job.name, enabled=True, schedule=job.schedule, config=job.default_config))
    await session.commit()


def _summary(result: JobResult) -> str:
    return '；'.join(result.messages)[:1000]


async def run_job(name: str, trigger: str, fetcher, run_id: str | None = None) -> str:
    """執行一個工作並記錄結果，回傳 crawler_runs.id。同一工作同時只會有一個在跑（advisory lock）。"""
    job = JOBS[name]
    run_id = run_id or new_id('run')
    async with SessionLocal() as s:
        if await s.get(CrawlerRun, run_id) is None:
            s.add(CrawlerRun(id=run_id, job=name, status='running', trigger=trigger, started_at=datetime.now(UTC)))
            await s.commit()

    async with engine.connect() as lock_conn:
        got = (await lock_conn.execute(text('SELECT pg_try_advisory_lock(hashtext(:k))'),
                                       {'k': f'crawler:{name}'})).scalar()
        await lock_conn.commit()
        try:
            if not got:
                result = JobResult(skipped=True, messages=['上一次執行尚未結束，略過'])
            else:
                async with SessionLocal() as s:
                    cfg = await s.get(CrawlerJob, name)
                    config = {**job.default_config, **(cfg.config if cfg else {})}
                    try:
                        result = await job.run(s, fetcher, config)
                        await s.commit()
                    except Exception as e:  # noqa: BLE001
                        await s.rollback()
                        logger.exception('爬蟲 %s 執行失敗', name)
                        result = JobResult(failed=True, messages=[f'{type(e).__name__}：{e}'])
        finally:
            if got:
                await lock_conn.execute(text('SELECT pg_advisory_unlock(hashtext(:k))'), {'k': f'crawler:{name}'})
                await lock_conn.commit()

    status = 'failed' if result.failed else 'skipped' if result.skipped else 'success'
    async with SessionLocal() as s:
        run = await s.get(CrawlerRun, run_id)
        run.status, run.rows, run.message = status, result.rows, _summary(result)
        run.finished_at = datetime.now(UTC)
        if settings.CRAWLER_RUN_RETENTION_DAYS > 0:
            cutoff = datetime.now(UTC) - timedelta(days=settings.CRAWLER_RUN_RETENTION_DAYS)
            await s.execute(delete(CrawlerRun).where(CrawlerRun.started_at < cutoff,
                                                     CrawlerRun.status != 'running'))
        await s.commit()
    logger.info('爬蟲 %s（%s）%s：%s', name, trigger, status, _summary(result))
    return run_id
