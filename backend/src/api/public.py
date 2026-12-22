"""公開端點共用：每個 IP 的速率限制、Cache-Control。

帶正確的 X-API-Key 不受速率限制：唯讀金鑰 PUBLIC_API_KEYS（給 PFT 等外部程式），或管理用的 API_KEY。
唯讀金鑰只在這裡有效，管理 / 匯入端點（require_admin_or_api_key）只認 API_KEY。

速率限制存在行程記憶體：多台 API 時各自計算；需要全域限制時改放 nginx / Redis。
取得真實 IP 需 uvicorn --proxy-headers（Dockerfile 已設定），否則所有人都算成 nginx 的 IP。
"""
import secrets
import time
from collections import deque

from fastapi import Header, HTTPException, Request, Response, status

from src import settings

WINDOW = 60.0
_hits: dict[str, deque] = {}
_last_sweep = 0.0


def _sweep(now: float) -> None:
    global _last_sweep
    if now - _last_sweep < WINDOW:
        return
    _last_sweep = now
    for ip in [ip for ip, q in _hits.items() if not q or now - q[-1] > WINDOW]:
        _hits.pop(ip, None)


def reset() -> None:
    _hits.clear()


def is_known_key(key: str) -> bool:
    """唯讀金鑰或管理金鑰（逐一以固定時間比較）。"""
    ok = False
    for k in [*settings.PUBLIC_API_KEYS, *([settings.API_KEY] if settings.API_KEY else [])]:
        ok |= secrets.compare_digest(key.encode(), k.encode())
    return ok


async def public_endpoint(request: Request, response: Response,
                          x_api_key: str | None = Header(default=None)) -> None:
    response.headers['Cache-Control'] = f'public, max-age={settings.PUBLIC_CACHE_SECONDS}'
    limit = settings.PUBLIC_RATE_LIMIT_PER_MINUTE
    if limit <= 0:
        return
    if x_api_key and is_known_key(x_api_key):
        return
    ip = request.client.host if request.client else 'unknown'
    now = time.monotonic()
    _sweep(now)
    q = _hits.setdefault(ip, deque())
    while q and now - q[0] > WINDOW:
        q.popleft()
    if len(q) >= limit:
        retry = max(1, int(WINDOW - (now - q[0])) + 1)
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, f'請求太頻繁，請 {retry} 秒後再試',
                            headers={'Retry-After': str(retry)})
    q.append(now)
