"""爬蟲共用的 HTTP 抓取：固定 User-Agent、同一主機請求間隔、重試退避、遵守 robots.txt。

測試時以 FakeFetcher（同樣的 get_json / get_bytes 介面）替換 app.state.fetcher。
"""
import asyncio
import json
import logging
import time
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from src import settings

logger = logging.getLogger(__name__)
RETRY_STATUS = {429, 500, 502, 503, 504}
ROBOTS_TTL = 24 * 3600


class FetchError(Exception):
    pass


class Fetcher:
    def __init__(self, client: httpx.AsyncClient | None = None):
        self.client = client or httpx.AsyncClient(
            headers={'User-Agent': settings.CRAWLER_USER_AGENT, 'Accept': 'application/json, */*'},
            timeout=settings.CRAWLER_TIMEOUT, follow_redirects=True)
        self._last: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._robots: dict[str, tuple[float, RobotFileParser | None]] = {}

    async def aclose(self) -> None:
        await self.client.aclose()

    async def _wait_turn(self, host: str) -> None:
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            wait = self._last.get(host, 0) + settings.CRAWLER_MIN_INTERVAL_SECONDS - time.monotonic()
            if wait > 0:
                await asyncio.sleep(wait)
            self._last[host] = time.monotonic()

    async def _allowed(self, url: str) -> bool:
        if not settings.CRAWLER_RESPECT_ROBOTS:
            return True
        parts = urlsplit(url)
        origin = f'{parts.scheme}://{parts.netloc}'
        cached = self._robots.get(origin)
        if cached is None or time.monotonic() - cached[0] > ROBOTS_TTL:
            parser: RobotFileParser | None = None
            try:
                await self._wait_turn(parts.netloc)
                r = await self.client.get(f'{origin}/robots.txt')
                if r.status_code == 200:
                    parser = RobotFileParser()
                    parser.parse(r.text.splitlines())
            except httpx.HTTPError:
                parser = None                      # 取不到 robots.txt 視為未限制
            cached = (time.monotonic(), parser)
            self._robots[origin] = cached
        parser = cached[1]
        return parser is None or parser.can_fetch(settings.CRAWLER_USER_AGENT, url)

    async def get_bytes(self, url: str, params: dict | None = None) -> bytes:
        if not await self._allowed(url):
            raise FetchError(f'robots.txt 不允許抓取：{url}')
        host = urlsplit(url).netloc
        last_error = ''
        for attempt in range(settings.CRAWLER_MAX_RETRIES + 1):
            if attempt:
                await asyncio.sleep(settings.CRAWLER_BACKOFF_SECONDS * 2 ** (attempt - 1))
            await self._wait_turn(host)
            try:
                r = await self.client.get(url, params=params)
            except httpx.HTTPError as e:
                last_error = f'{type(e).__name__}'
                continue
            if r.status_code in RETRY_STATUS:
                last_error = f'HTTP {r.status_code}'
                continue
            if r.status_code >= 400:
                raise FetchError(f'HTTP {r.status_code}：{url}')
            return r.content
        raise FetchError(f'{last_error}（已重試 {settings.CRAWLER_MAX_RETRIES} 次）：{url}')

    async def get_json(self, url: str, params: dict | None = None):
        raw = await self.get_bytes(url, params)
        try:
            return json.loads(raw.decode('utf-8-sig'))
        except ValueError:
            raise FetchError(f'回應不是 JSON：{url}') from None
