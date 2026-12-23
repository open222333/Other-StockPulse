"""管理後台：使用者管理（列表、停用、改角色、重設密碼）。需 admin。

保護規則：不能停用或降級自己；不能讓系統沒有任何啟用中的管理員；自己的密碼請用 /auth/change-password。
停用、重設密碼都會讓該使用者既有的登入立即失效（停用看 is_active，重設密碼遞增 token_version）。
"""
import secrets

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.common import PageQuery, PageSizeQuery, get_or_404, paginate
from src.api.deps import require_role
from src.auth import hash_password
from src.db import get_session
from src.models import User, WatchlistItem, Webhook
from src.schemas import AdminUserOut, AdminUserPatch, Page, PasswordResetIn, PasswordResetOut, Role

router = APIRouter(prefix='/admin/users', tags=['users'])

_watch = (select(func.count()).where(WatchlistItem.user_id == User.id).correlate(User).scalar_subquery())
_hooks = (select(func.count()).where(Webhook.user_id == User.id).correlate(User).scalar_subquery())


def _out(u: User, watch: int = 0, hooks: int = 0) -> AdminUserOut:
    return AdminUserOut(id=u.id, username=u.username, name=u.name or u.username, email=u.email, role=u.role,
                        is_active=u.is_active, created_at=u.created_at, last_login_at=u.last_login_at,
                        watchlist_count=watch, webhook_count=hooks)


async def _counts(session: AsyncSession, user_id: str) -> tuple[int, int]:
    return (await session.execute(select(_watch, _hooks).select_from(User).where(User.id == user_id))).one()


async def _other_active_admins(session: AsyncSession, user_id: str) -> int:
    return (await session.execute(select(func.count()).where(
        User.role == 'admin', User.is_active.is_(True), User.id != user_id))).scalar_one()


@router.get('', response_model=Page[AdminUserOut])
async def list_users(q: str | None = Query(None, max_length=100, description='帳號、名稱或 Email'),
                     role: Role | None = None, is_active: bool | None = None,
                     page: int = PageQuery, page_size: int = PageSizeQuery,
                     admin: User = Depends(require_role('admin')), session: AsyncSession = Depends(get_session)):
    stmt = select(User, _watch, _hooks)
    if q and q.strip():
        like = f'%{q.strip().lower()}%'
        stmt = stmt.where(or_(func.lower(User.username).like(like), func.lower(User.name).like(like),
                              func.lower(User.email).like(like)))
    if role:
        stmt = stmt.where(User.role == role)
    if is_active is not None:
        stmt = stmt.where(User.is_active.is_(is_active))
    stmt = stmt.order_by(User.created_at.desc(), User.id)
    return await paginate(session, stmt, page, page_size, lambda r: _out(*r))


@router.patch('/{user_id}', response_model=AdminUserOut)
async def update_user(user_id: str, body: AdminUserPatch, admin: User = Depends(require_role('admin')),
                      session: AsyncSession = Depends(get_session)):
    u = await get_or_404(session, User, user_id, '使用者')
    demote = body.role is not None and body.role != 'admin' and u.role == 'admin'
    deactivate = body.is_active is False and u.is_active
    if u.id == admin.id and (demote or deactivate):
        raise HTTPException(status.HTTP_409_CONFLICT, '不能停用或降級自己的帳號')
    if (demote or deactivate) and u.role == 'admin' and not await _other_active_admins(session, u.id):
        raise HTTPException(status.HTTP_409_CONFLICT, '至少要保留一個啟用中的管理員')
    if body.name is not None:
        u.name = body.name.strip()
    if body.role is not None:
        u.role = body.role
    if body.is_active is not None:
        u.is_active = body.is_active
    await session.commit()
    return _out(u, *await _counts(session, u.id))


@router.post('/{user_id}/reset-password', response_model=PasswordResetOut)
async def reset_password(user_id: str, body: PasswordResetIn, admin: User = Depends(require_role('admin')),
                         session: AsyncSession = Depends(get_session)):
    """設定新密碼（或產生臨時密碼），該使用者既有的登入全部失效。"""
    u = await get_or_404(session, User, user_id, '使用者')
    if u.id == admin.id:
        raise HTTPException(status.HTTP_409_CONFLICT, '自己的密碼請到設定頁變更')
    temp = None if body.new_password else secrets.token_urlsafe(12)
    u.password_hash = hash_password(body.new_password or temp)
    u.token_version = (u.token_version or 0) + 1
    await session.commit()
    return PasswordResetOut(temporary_password=temp)
