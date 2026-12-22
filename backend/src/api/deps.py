import secrets
from collections.abc import Callable

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from src import settings
from src.auth import decode_token_claims
from src.db import SessionLocal
from src.embedding import EmbeddingProvider
from src.models import User

_bearer = HTTPBearer(auto_error=False)


def get_provider(request: Request) -> EmbeddingProvider:
    return request.app.state.provider


async def _load_user(token: str) -> User | None:
    """以獨立的 session 查詢登入者，避免在路由的 session 上先開交易（有些路由會自行 session.begin()）。"""
    claims = decode_token_claims(token)
    if claims is None:
        return None
    user_id, version = claims
    async with SessionLocal() as s:
        user = await s.get(User, user_id)
    # 停用帳號、改過密碼（token_version 已遞增）的舊 token 都視為未登入
    return user if user and user.is_active and user.token_version == version else None


def _unauthorized(detail: str = '未登入或登入已過期') -> HTTPException:
    return HTTPException(status.HTTP_401_UNAUTHORIZED, detail, headers={'WWW-Authenticate': 'Bearer'})


async def get_optional_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> User | None:
    """公開端點用：有帶有效 token 回傳使用者，否則 None（帶了無效 token 也視為訪客）。"""
    return await _load_user(creds.credentials) if creds else None


async def get_current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> User:
    """需登入的端點用：未登入、token 無效 / 過期、帳號停用皆回 401。
    回傳的 User 不屬於路由的 session；要修改時先用 session.get(User, user.id) 重新取得。"""
    user = await _load_user(creds.credentials) if creds else None
    if user is None:
        raise _unauthorized()
    return user


def require_role(*roles: str) -> Callable:
    """限定角色：Depends(require_role('admin'))。已登入但角色不符回 403。"""
    async def dep(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, '沒有權限')
        return user
    return dep


async def require_admin_or_api_key(
    x_api_key: str | None = Header(default=None),
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> None:
    """管理 / 內部匯入端點：管理員登入，或（有設定 API_KEY 時）帶正確的 X-API-Key（給爬蟲、腳本用）。"""
    if settings.API_KEY and x_api_key and secrets.compare_digest(x_api_key, settings.API_KEY):
        return
    user = await get_current_user(creds)
    if user.role != 'admin':
        raise HTTPException(status.HTTP_403_FORBIDDEN, '沒有權限')
