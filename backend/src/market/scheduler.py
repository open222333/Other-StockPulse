"""APScheduler：依 crawler_jobs 的 cron（台北時間）排程。管理後台修改設定後呼叫 reload()。

多台 API 都開排程也不會重複執行：run_job 以 PostgreSQL advisory lock 確保同一工作同時只跑一個。
"""
import logging

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from sqlalchemy import select

from src.db import SessionLocal
from src.market.jobs import JOBS, ensure_jobs, run_job
from src.market.parse import TAIPEI
from src.models import CrawlerJob

logger = logging.getLogger(__name__)


def parse_cron(expr: str) -> CronTrigger:
    """驗證並建立 cron trigger（5 欄：分 時 日 月 週）；格式錯誤拋 ValueError。"""
    if len(expr.split()) != 5:
        raise ValueError('cron 需為 5 欄：分 時 日 月 週，例如 "40 14 * * 1-5"')
    return CronTrigger.from_crontab(expr, timezone=TAIPEI)


class CrawlerScheduler:
    def __init__(self, fetcher):
        self.fetcher = fetcher
        self.scheduler = AsyncIOScheduler(timezone=TAIPEI)

    async def start(self) -> None:
        async with SessionLocal() as s:
            await ensure_jobs(s)
        await self.reload()
        self.scheduler.start()

    async def reload(self) -> None:
        async with SessionLocal() as s:
            rows = (await s.execute(select(CrawlerJob))).scalars().all()
        for job in self.scheduler.get_jobs():
            job.remove()
        for row in rows:
            if row.name not in JOBS or not row.enabled:
                continue
            try:
                trigger = parse_cron(row.schedule)
            except ValueError:
                logger.error('爬蟲 %s 的排程格式錯誤：%s', row.name, row.schedule)
                continue
            self.scheduler.add_job(run_job, trigger, args=[row.name, 'schedule', self.fetcher], id=row.name,
                                   max_instances=1, coalesce=True, misfire_grace_time=600)

    def next_run(self, name: str):
        job = self.scheduler.get_job(name)
        return job.next_run_time if job else None

    def shutdown(self) -> None:
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
