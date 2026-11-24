"""會員登入：回應格式對應前端 frontend/src/api/adapters.ts（toSession / toUser）。"""
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from src import settings
from src.api.deps import get_current_user
from src.auth import create_token, hash_password, verify_password
from src.db import get_session
from src.models import User
from src.schemas import LoginIn, PasswordChangeIn, RegisterIn, SessionOut, UserOut

router = APIRouter(prefix='/auth', tags=['auth'])


def user_out(u: User) -> UserOut:
    return UserOut(id=u.id, username=u.username, name=u.name or u.username, email=u.email, role=u.role)


def _session(u: User) -> SessionOut:
    return SessionOut(access_token=create_token(u.id, u.role), expires_in=settings.JWT_EXPIRE_MINUTES * 60,
                      user=user_out(u))


@router.post('/login', response_model=SessionOut)
async def login(body: LoginIn, session: AsyncSession = Depends(get_session)):
    """帳號或 Email 皆可登入。"""
    name = body.username.strip().lower()
    user = (await session.execute(
        select(User).where(or_(func.lower(User.username) == name, func.lower(User.email) == name))
    )).scalar_one_or_none()
    if not verify_password(body.password, user.password_hash if user else None) or not user.is_active:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, '帳號或密碼錯誤')
    user.last_login_at = datetime.now(UTC)
    await session.commit()
    return _session(user)


@router.post('/register', response_model=SessionOut, status_code=status.HTTP_201_CREATED)
async def register(body: RegisterIn, session: AsyncSession = Depends(get_session)):
    """一般會員註冊（role 固定 viewer），成功後直接登入。"""
    if not settings.ALLOW_REGISTRATION:
        raise HTTPException(status.HTTP_403_FORBIDDEN, '目前未開放註冊')
    username = body.username.strip()
    email = body.email.strip().lower() if body.email else None
    dup = await session.execute(select(User.id).where(or_(
        func.lower(User.username) == username.lower(),
        *([func.lower(User.email) == email] if email else []),
    )))
    if dup.first():
        raise HTTPException(status.HTTP_409_CONFLICT, '帳號或 Email 已被使用')
    user = User(username=username, email=email, name=body.name.strip() or username,
                password_hash=hash_password(body.password), role='viewer')
    session.add(user)
    try:
        await session.commit()
    except IntegrityError:   # 同時註冊同一帳號，由唯一索引擋下
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, '帳號或 Email 已被使用') from None
    return _session(user)


@router.get('/me', response_model=UserOut)
async def me(user: User = Depends(get_current_user)):
    return user_out(user)


@router.post('/change-password', status_code=status.HTTP_204_NO_CONTENT)
async def change_password(body: PasswordChangeIn, user: User = Depends(get_current_user),
                          session: AsyncSession = Depends(get_session)):
    if not verify_password(body.old_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, '目前密碼不正確')
    row = await session.get(User, user.id)
    row.password_hash = hash_password(body.new_password)
    await session.commit()
