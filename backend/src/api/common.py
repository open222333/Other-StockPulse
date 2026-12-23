"""API 共用小工具：分頁、依 id 取得否則 404、白名單驗證、只顯示一次的 secret。"""
from collections.abc import Callable, Iterable
from typing import TypeVar

from fastapi import HTTPException, Query, status
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Base

M = TypeVar('M', bound=Base)

PageQuery = Query(1, ge=1, description='頁碼，從 1 開始')
PageSizeQuery = Query(50, ge=1, le=200, description='每頁筆數')


async def paginate(session: AsyncSession, stmt: Select, page: int, page_size: int, convert: Callable) -> dict:
    """回傳 {items, total, page, page_size}（對應 schemas.Page）。convert 收到 stmt 的一列（Row）。"""
    total = (await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    rows = (await session.execute(stmt.limit(page_size).offset((page - 1) * page_size))).all()
    return {'items': [convert(r) for r in rows], 'total': total, 'page': page, 'page_size': page_size}


async def get_or_404(session: AsyncSession, model: type[M], id_: str, label: str) -> M:
    obj = await session.get(model, id_)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f'找不到{label}')
    return obj


def validate_choices(values: Iterable[str], allowed: Iterable[str], label: str) -> list[str]:
    """不在 allowed 內回 422；回傳去重排序後的值。"""
    allowed = set(allowed)
    bad = [v for v in values if v not in allowed]
    if bad:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f'不支援的{label}：{", ".join(bad)}')
    return sorted(set(values))


def reveal_secret(created_cls, out, secret: str):
    """建立或重設 secret 時的回應：一般輸出 + secret（只在這兩個時機回傳一次）。"""
    return created_cls(**out.model_dump(), secret=secret)


async def rotate_secret(session: AsyncSession, obj) -> str:
    """產生新的 secret 並儲存，舊的立即失效。"""
    from src.webhooks.signing import new_secret
    obj.secret = new_secret()
    await session.commit()
    return obj.secret
