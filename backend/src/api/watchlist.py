"""會員自選股（需登入）。只記代號與順序，不收任何持股數量或金額。"""
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException, Path, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src import settings
from src.api.deps import get_current_user
from src.db import get_session
from src.models import DailyPrice, Stock, User, WatchlistItem
from src.schemas import WatchlistItemOut, WatchlistOrderIn

router = APIRouter(prefix='/me/watchlist', tags=['watchlist'])
SymbolPath = Path(pattern=r'^[0-9A-Za-z]{4,6}$', description='股票代號，例如 2330')


def _pct(close: Decimal | None, change: Decimal | None) -> Decimal | None:
    if close is None or change is None or close == change:      # 前一日收盤 = close - change，不可為 0
        return None
    return (change / (close - change) * 100).quantize(Decimal('0.01'), ROUND_HALF_UP)


async def _items(session: AsyncSession, user_id: str) -> list[WatchlistItemOut]:
    # 每檔最新一筆收盤價（DISTINCT ON）
    latest = (select(DailyPrice.symbol, DailyPrice.trade_date, DailyPrice.close, DailyPrice.change)
              .join(WatchlistItem, (WatchlistItem.symbol == DailyPrice.symbol) & (WatchlistItem.user_id == user_id))
              .distinct(DailyPrice.symbol).order_by(DailyPrice.symbol, DailyPrice.trade_date.desc()).subquery())
    rows = (await session.execute(
        select(WatchlistItem, Stock, latest.c.trade_date, latest.c.close, latest.c.change)
        .join(Stock, Stock.symbol == WatchlistItem.symbol)
        .outerjoin(latest, latest.c.symbol == WatchlistItem.symbol)
        .where(WatchlistItem.user_id == user_id)
        .order_by(WatchlistItem.sort_order, WatchlistItem.created_at))).all()
    return [WatchlistItemOut(symbol=s.symbol, market=s.market, name=s.name, short_name=s.short_name, kind=s.kind,
                             sort_order=w.sort_order, added_at=w.created_at, trade_date=d, close=c, change=ch,
                             change_percent=_pct(c, ch))
            for w, s, d, c, ch in rows]


@router.get('', response_model=list[WatchlistItemOut])
async def list_watchlist(user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    """依排序回傳，附最新收盤價。"""
    return await _items(session, user.id)


@router.put('/{symbol}', response_model=list[WatchlistItemOut])
async def add_to_watchlist(symbol: str = SymbolPath, user: User = Depends(get_current_user),
                           session: AsyncSession = Depends(get_session)):
    """加入自選股（已在清單中則不變），排在最後。回傳更新後的清單。"""
    symbol = symbol.upper()
    if await session.get(Stock, symbol) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f'找不到股票 {symbol}')
    count, max_order = (await session.execute(
        select(func.count(), func.coalesce(func.max(WatchlistItem.sort_order), -1))
        .where(WatchlistItem.user_id == user.id))).one()
    exists = (await session.execute(select(WatchlistItem.symbol).where(
        WatchlistItem.user_id == user.id, WatchlistItem.symbol == symbol))).first()
    if not exists:
        if count >= settings.WATCHLIST_MAX:
            raise HTTPException(status.HTTP_409_CONFLICT, f'自選股最多 {settings.WATCHLIST_MAX} 檔')
        await session.execute(insert(WatchlistItem).values(user_id=user.id, symbol=symbol, sort_order=max_order + 1)
                              .on_conflict_do_nothing())
        await session.commit()
    return await _items(session, user.id)


@router.delete('/{symbol}', response_model=list[WatchlistItemOut])
async def remove_from_watchlist(symbol: str = SymbolPath, user: User = Depends(get_current_user),
                                session: AsyncSession = Depends(get_session)):
    """移除（不在清單中也回 200）。回傳更新後的清單。"""
    await session.execute(delete(WatchlistItem).where(WatchlistItem.user_id == user.id,
                                                      WatchlistItem.symbol == symbol.upper()))
    await session.commit()
    return await _items(session, user.id)


@router.put('', response_model=list[WatchlistItemOut])
async def reorder_watchlist(body: WatchlistOrderIn, user: User = Depends(get_current_user),
                            session: AsyncSession = Depends(get_session)):
    """重新排序：依 symbols 的順序；未列出的接在後面、維持原本相對順序。不在清單中的代號忽略。"""
    current = [i.symbol for i in await _items(session, user.id)]
    wanted = list(dict.fromkeys(s.upper() for s in body.symbols if s.upper() in current))
    order = wanted + [s for s in current if s not in wanted]
    for i, s in enumerate(order):
        await session.execute(update(WatchlistItem).where(WatchlistItem.user_id == user.id,
                                                          WatchlistItem.symbol == s).values(sort_order=i))
    await session.commit()
    return await _items(session, user.id)
