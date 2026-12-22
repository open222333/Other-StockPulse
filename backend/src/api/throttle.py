"""嘗試次數限制：登入 / 註冊 / 改密碼（防暴力破解）、webhook 測試推送。

只記錄「失敗」：同一個 key 在時間窗內失敗達上限就暫時拒絕，成功登入會清除該 IP + 帳號的紀錄。
三種 key 互相補足：
- ip+帳號：一般的猜密碼（上限低）
- ip：同一 IP 換帳號猜（撞庫）
- 帳號：多個 IP 分散猜同一帳號（上限較高，避免有人故意讓別人被鎖太久）

存在行程記憶體：多台 API 時各自計算；需要全域限制時改放 Redis。
"""
import time
from collections import deque

from fastapi import HTTPException, Request, status

from src import settings

_fails: dict[str, deque] = {}
_last_sweep = 0.0


def reset() -> None:
    _fails.clear()


def client_ip(request: Request) -> str:
    return request.client.host if request.client else 'unknown'


def _window() -> float:
    return float(settings.AUTH_THROTTLE_WINDOW_SECONDS)


def _sweep(now: float) -> None:
    global _last_sweep
    if now - _last_sweep < 60:
        return
    _last_sweep = now
    w = _window()
    for k in [k for k, q in _fails.items() if not q or now - q[-1] > w]:
        _fails.pop(k, None)


def _trim(key: str, now: float, window: float) -> deque:
    q = _fails.setdefault(key, deque())
    while q and now - q[0] > window:
        q.popleft()
    return q


def check(limits: list[tuple[str, int]], *, window: float | None = None, detail: str | None = None) -> None:
    """任何一個 key 達上限就回 429（帶 Retry-After）。limit <= 0 代表不限制。detail 可自訂訊息。"""
    now = time.monotonic()
    w = window or _window()
    _sweep(now)
    for key, limit in limits:
        if limit <= 0:
            continue
        q = _trim(key, now, w)
        if len(q) >= limit:
            retry = max(1, int(w - (now - q[0])) + 1)
            minutes = max(1, (retry + 59) // 60)
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                detail or f'嘗試次數過多，請 {minutes} 分鐘後再試',
                                headers={'Retry-After': str(retry)})


def record(*keys: str) -> None:
    now = time.monotonic()
    for k in keys:
        _fails.setdefault(k, deque()).append(now)


def clear(*keys: str) -> None:
    for k in keys:
        _fails.pop(k, None)


# ── 各端點用的 key ──
def login_keys(ip: str, account: str) -> list[tuple[str, int]]:
    a = account.strip().lower()
    return [(f'login:ip+acct:{ip}:{a}', settings.AUTH_LOGIN_MAX_FAILURES),
            (f'login:ip:{ip}', settings.AUTH_LOGIN_IP_MAX_FAILURES),
            (f'login:acct:{a}', settings.AUTH_LOGIN_ACCOUNT_MAX_FAILURES)]


def register_key(ip: str) -> list[tuple[str, int]]:
    return [(f'register:ip:{ip}', settings.AUTH_REGISTER_PER_IP_PER_HOUR)]


def password_key(user_id: str) -> list[tuple[str, int]]:
    return [(f'password:user:{user_id}', settings.AUTH_LOGIN_MAX_FAILURES)]
