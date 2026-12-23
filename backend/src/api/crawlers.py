"""管理後台：爬蟲工作設定（啟用、排程、資料來源）、手動執行、執行紀錄。"""
import asyncio
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.deps import require_role
from src.api.common import paginate
from src.db import get_session
from src.market.jobs import JOBS, ensure_jobs, run_job
from src.market.scheduler import parse_cron
from src.models import CrawlerJob, CrawlerRun, new_id
from src.schemas import CrawlerJobOut, CrawlerJobPatch, CrawlerRunOut, NewsFeedIn, Page

router = APIRouter(prefix='/admin/crawlers', tags=['crawlers'], dependencies=[Depends(require_role('admin'))])
_feeds = TypeAdapter(list[NewsFeedIn])


def _scheduler(request: Request):
    return getattr(request.app.state, 'scheduler', None)


async def _last_runs(session: AsyncSession) -> dict[str, CrawlerRun]:
    sub = (select(CrawlerRun.job, func.max(CrawlerRun.started_at).label('latest'))
           .group_by(CrawlerRun.job).subquery())
    rows = (await session.execute(select(CrawlerRun).join(sub, and_(
        sub.c.job == CrawlerRun.job, sub.c.latest == CrawlerRun.started_at)))).scalars()
    return {r.job: r for r in rows}


def _out(row: CrawlerJob, last: CrawlerRun | None, scheduler) -> CrawlerJobOut:
    job = JOBS[row.name]
    return CrawlerJobOut(name=row.name, title=job.title, description=job.description, enabled=row.enabled,
                         schedule=row.schedule, config=row.config,
                         next_run_at=scheduler.next_run(row.name) if scheduler and row.enabled else None,
                         last_run=CrawlerRunOut.model_validate(last, from_attributes=True) if last else None)


async def _get(session: AsyncSession, name: str) -> CrawlerJob:
    if name not in JOBS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f'找不到工作 {name}')
    row = await session.get(CrawlerJob, name)
    if row is None:
        await ensure_jobs(session)
        row = await session.get(CrawlerJob, name)
    return row


@router.get('', response_model=list[CrawlerJobOut])
async def list_jobs(request: Request, session: AsyncSession = Depends(get_session)):
    await ensure_jobs(session)
    rows = {r.name: r for r in (await session.execute(select(CrawlerJob))).scalars()}
    last = await _last_runs(session)
    return [_out(rows[name], last.get(name), _scheduler(request)) for name in JOBS if name in rows]


@router.patch('/{name}', response_model=CrawlerJobOut)
async def update_job(name: str, body: CrawlerJobPatch, request: Request,
                     session: AsyncSession = Depends(get_session)):
    row = await _get(session, name)
    if body.schedule is not None:
        try:
            parse_cron(body.schedule.strip())
        except ValueError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f'排程格式錯誤：{e}') from None
        row.schedule = body.schedule.strip()
    if body.enabled is not None:
        row.enabled = body.enabled
    if body.config is not None:
        config = dict(body.config)
        if name == 'news':
            try:
                feeds = _feeds.validate_python(config.get('feeds') or [])
            except ValidationError as e:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f'新聞來源格式錯誤：{e.errors(include_url=False)[0]["msg"]}') from None
            if len({f.name for f in feeds}) != len(feeds):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, '新聞來源名稱不可重複')
            config['feeds'] = [{'name': f.name, 'url': str(f.url)} for f in feeds]
        urls = config.get('urls')
        if urls is not None and (not isinstance(urls, dict) or not all(
                isinstance(v, str) and v.startswith('https://') for v in urls.values())):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, 'urls 需為 {"TWSE": "https://...", "TPEX": "https://..."}')
        row.config = config
    row.updated_at = datetime.now(UTC)
    await session.commit()
    scheduler = _scheduler(request)
    if scheduler:
        await scheduler.reload()
    last = (await _last_runs(session)).get(name)
    return _out(row, last, scheduler)


@router.post('/{name}/run', response_model=CrawlerRunOut, status_code=202)
async def run_now(name: str, request: Request, wait: bool = Query(False, description='等執行完才回應（測試、腳本用）'),
                  session: AsyncSession = Depends(get_session)):
    await _get(session, name)
    fetcher = request.app.state.fetcher
    run = CrawlerRun(id=new_id('run'), job=name, status='running', trigger='manual', started_at=datetime.now(UTC))
    session.add(run)
    await session.commit()
    if wait:
        await run_job(name, 'manual', fetcher, run_id=run.id)
    else:
        tasks: set = request.app.state.crawler_tasks
        task = asyncio.create_task(run_job(name, 'manual', fetcher, run_id=run.id))
        tasks.add(task)
        task.add_done_callback(tasks.discard)
    await session.refresh(run)
    return CrawlerRunOut.model_validate(run, from_attributes=True)


@router.get('/runs', response_model=Page[CrawlerRunOut])
async def list_runs(job: str | None = None, status: str | None = Query(None, pattern='^(running|success|failed|skipped)$'),
                    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                    session: AsyncSession = Depends(get_session)):
    stmt = select(CrawlerRun).order_by(CrawlerRun.started_at.desc(), CrawlerRun.id)
    if job:
        stmt = stmt.where(CrawlerRun.job == job)
    if status:
        stmt = stmt.where(CrawlerRun.status == status)
    return await paginate(session, stmt, page, page_size,
                          lambda r: CrawlerRunOut.model_validate(r[0], from_attributes=True))
