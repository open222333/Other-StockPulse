"""公開的台股資料端點（免登入、唯讀；速率限制與 Cache-Control 見 api/public.py）。

規則（PFT 依賴）：股票以「市場 + 代號」識別；價格、金額、比例為字串；日期為台北時間交易日 YYYY-MM-DD；
列表為 {items, total, page, page_size}；錯誤為 {detail}。
"""
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from src.api.public import public_endpoint
from src.db import get_session
from src.market.parse import TAIPEI
from src.models import Announcement, CorporateAction, DailyPrice, InstitutionalTrade, NewsItem, Stock
from src.schemas import (AnnouncementOut, BatchPriceOut, BatchPricesOut, CorporateActionOut, InstitutionalOut,
                         MarketOverviewOut, MarketStatOut, MoverOut, NewsOut, Page, PriceOut, StockOut,
                         StockPricesOut)

router = APIRouter(tags=['market'], dependencies=[Depends(public_endpoint)])

SymbolPath = Path(pattern=r'^[0-9A-Za-z]{4,6}$', description='股票代號，例如 2330')
MAX_BATCH_SYMBOLS = 100
MAX_BATCH_DAYS = 400
MAX_HISTORY_DAYS = 3660


def today() -> date:
    return datetime.now(TAIPEI).date()


async def paginate(session: AsyncSession, stmt: Select, page: int, page_size: int, convert) -> dict:
    total = (await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))).scalar_one()
    rows = (await session.execute(stmt.limit(page_size).offset((page - 1) * page_size))).all()
    return {'items': [convert(r) for r in rows], 'total': total, 'page': page, 'page_size': page_size}


def _range(start: date | None, end: date | None, default_days: int, max_days: int) -> tuple[date, date]:
    end = end or today()
    start = start or end - timedelta(days=default_days)
    if start > end:
        raise HTTPException(422, 'start 不可晚於 end')
    if (end - start).days > max_days:
        raise HTTPException(422, f'日期區間最多 {max_days} 天')
    return start, end


def _stock(s: Stock) -> StockOut:
    return StockOut.model_validate(s, from_attributes=True)


async def _get_stock(session: AsyncSession, symbol: str) -> Stock:
    s = await session.get(Stock, symbol.upper())
    if s is None:
        raise HTTPException(404, f'找不到股票 {symbol.upper()}')
    return s


# ── 股票主檔 ──
@router.get('/stocks', response_model=Page[StockOut])
async def search_stocks(q: str = Query('', max_length=50, description='代號或名稱'),
                        market: str | None = Query(None, pattern='^(TWSE|TPEX)$'),
                        kind: str | None = Query(None, pattern='^(stock|etf)$'),
                        page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                        session: AsyncSession = Depends(get_session)):
    stmt = select(Stock).where(Stock.is_active.is_(True))
    q = q.strip()
    if q:
        like = f'%{q}%'
        stmt = stmt.where(or_(Stock.symbol.ilike(f'{q}%'), Stock.name.ilike(like), Stock.short_name.ilike(like)))
        rank = case((func.upper(Stock.symbol) == q.upper(), 0), (Stock.symbol.ilike(f'{q}%'), 1),
                    (Stock.short_name.ilike(f'{q}%'), 2), else_=3)
        stmt = stmt.order_by(rank, Stock.symbol)
    else:
        stmt = stmt.order_by(Stock.symbol)
    if market:
        stmt = stmt.where(Stock.market == market)
    if kind:
        stmt = stmt.where(Stock.kind == kind)
    return await paginate(session, stmt, page, page_size, lambda r: _stock(r[0]))


@router.get('/stocks/{symbol}', response_model=StockOut)
async def get_stock(symbol: str = SymbolPath, session: AsyncSession = Depends(get_session)):
    return _stock(await _get_stock(session, symbol))


@router.get('/stocks/{symbol}/prices', response_model=StockPricesOut)
async def stock_prices(symbol: str = SymbolPath, start: date | None = None, end: date | None = None,
                       session: AsyncSession = Depends(get_session)):
    """單一股票的收盤價走勢（預設最近一年，最多 10 年），依日期由舊到新。"""
    s = await _get_stock(session, symbol)
    start, end = _range(start, end, 365, MAX_HISTORY_DAYS)
    rows = (await session.execute(select(DailyPrice).where(
        DailyPrice.symbol == s.symbol, DailyPrice.trade_date.between(start, end))
        .order_by(DailyPrice.trade_date))).scalars()
    return StockPricesOut(symbol=s.symbol, market=s.market,
                          items=[PriceOut.model_validate(p, from_attributes=True) for p in rows])


# ── 批次收盤價（PFT 每天收盤後打一次）──
def _parse_symbols(raw: str) -> list[tuple[str | None, str]]:
    out = []
    for part in raw.split(','):
        part = part.strip().upper()
        if not part:
            continue
        market, _, symbol = part.rpartition(':')
        if market and market not in ('TWSE', 'TPEX'):
            raise HTTPException(422, f'市場只能是 TWSE 或 TPEX：{part}')
        if not symbol.isalnum() or not 4 <= len(symbol) <= 6:
            raise HTTPException(422, f'代號格式錯誤：{part}')
        out.append((market or None, symbol))
    if not out:
        raise HTTPException(422, 'symbols 不可為空')
    if len(out) > MAX_BATCH_SYMBOLS:
        raise HTTPException(422, f'一次最多 {MAX_BATCH_SYMBOLS} 個代號')
    return out


@router.get('/prices', response_model=BatchPricesOut)
async def batch_prices(symbols: str = Query(..., description='逗號分隔，「市場:代號」或「代號」，例如 TWSE:2330,TPEX:6488'),
                       start: date | None = None, end: date | None = None,
                       session: AsyncSession = Depends(get_session)):
    """多個代號 × 日期區間的收盤價（預設最近 7 天，最多 400 天）。

    以代號查詢：股票轉上市櫃後用舊市場查詢仍會回傳資料，stocks 內的 market 為目前所屬市場，可據以更新。
    """
    wanted = _parse_symbols(symbols)
    start, end = _range(start, end, 7, MAX_BATCH_DAYS)
    codes = sorted({s for _, s in wanted})
    stocks = {s.symbol: s for s in (await session.execute(select(Stock).where(Stock.symbol.in_(codes)))).scalars()}
    rows = (await session.execute(select(DailyPrice).where(
        DailyPrice.symbol.in_(list(stocks)), DailyPrice.trade_date.between(start, end))
        .order_by(DailyPrice.symbol, DailyPrice.trade_date))).scalars()
    return BatchPricesOut(
        items=[BatchPriceOut.model_validate(p, from_attributes=True) for p in rows],
        stocks=[_stock(stocks[c]) for c in codes if c in stocks],
        missing=[c for c in codes if c not in stocks])


# ── 除權息 / 分割 / 減資行事曆 ──
@router.get('/corporate-actions', response_model=Page[CorporateActionOut])
async def corporate_actions(start: date | None = Query(None, description='除權息日起，預設 30 天前'),
                            end: date | None = Query(None, description='除權息日迄，預設 60 天後'),
                            symbol: str | None = Query(None, pattern=r'^[0-9A-Za-z]{4,6}$'),
                            type: str | None = Query(None, pattern='^(dividend|split|capital_reduction)$'),
                            page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                            session: AsyncSession = Depends(get_session)):
    t = today()
    start = start or t - timedelta(days=30)
    end = end or t + timedelta(days=60)
    if start > end or (end - start).days > MAX_HISTORY_DAYS:
        raise HTTPException(422, '日期區間錯誤')
    stmt = (select(CorporateAction, Stock.short_name).join(Stock, Stock.symbol == CorporateAction.symbol)
            .where(CorporateAction.ex_date.between(start, end))
            .order_by(CorporateAction.ex_date, CorporateAction.symbol))
    if symbol:
        stmt = stmt.where(CorporateAction.symbol == symbol.upper())
    if type:
        stmt = stmt.where(CorporateAction.action_type == type)
    return await paginate(session, stmt, page, page_size, lambda r: CorporateActionOut.model_validate(
        {**_attrs(r[0]), 'name': r[1]}))


def _attrs(obj) -> dict:
    return {c.key: getattr(obj, c.key) for c in obj.__table__.columns}


# ── 三大法人 ──
INST_SORT = {'total_net', 'foreign_net', 'trust_net', 'dealer_net'}


@router.get('/institutional', response_model=Page[InstitutionalOut])
async def institutional(trade_date: date | None = Query(None, alias='date', description='預設最近一個有資料的交易日'),
                        symbol: str | None = Query(None, pattern=r'^[0-9A-Za-z]{4,6}$'),
                        market: str | None = Query(None, pattern='^(TWSE|TPEX)$'),
                        sort: str = Query('total_net'), order: str = Query('desc', pattern='^(asc|desc)$'),
                        page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                        session: AsyncSession = Depends(get_session)):
    """指定 symbol 時回傳該股票最近的紀錄（不限日期，新到舊）；否則回傳某一交易日的全市場排行。"""
    if sort not in INST_SORT:
        raise HTTPException(422, f'sort 只能是 {", ".join(sorted(INST_SORT))}')
    stmt = select(InstitutionalTrade, Stock.short_name).join(Stock, Stock.symbol == InstitutionalTrade.symbol)
    if symbol:
        stmt = stmt.where(InstitutionalTrade.symbol == symbol.upper())
        if trade_date:
            stmt = stmt.where(InstitutionalTrade.trade_date == trade_date)
        stmt = stmt.order_by(InstitutionalTrade.trade_date.desc())
    else:
        if trade_date is None:
            latest = select(func.max(InstitutionalTrade.trade_date))
            if market:
                latest = latest.where(InstitutionalTrade.market == market)
            trade_date = (await session.execute(latest)).scalar()
        col = getattr(InstitutionalTrade, sort)
        stmt = stmt.where(InstitutionalTrade.trade_date == trade_date).order_by(
            col.desc() if order == 'desc' else col.asc(), InstitutionalTrade.symbol)
    if market:
        stmt = stmt.where(InstitutionalTrade.market == market)
    return await paginate(session, stmt, page, page_size, lambda r: InstitutionalOut.model_validate(
        {**_attrs(r[0]), 'name': r[1]}))


# ── 重大訊息 ──
@router.get('/announcements', response_model=Page[AnnouncementOut])
async def announcements(symbol: str | None = Query(None, pattern=r'^[0-9A-Za-z]{4,6}$'),
                        q: str = Query('', max_length=100),
                        page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                        session: AsyncSession = Depends(get_session)):
    stmt = select(Announcement).order_by(Announcement.published_at.desc(), Announcement.id)
    if symbol:
        stmt = stmt.where(Announcement.symbol == symbol.upper())
    if q.strip():
        stmt = stmt.where(or_(Announcement.title.ilike(f'%{q.strip()}%'),
                              Announcement.company_name.ilike(f'%{q.strip()}%')))
    return await paginate(session, stmt, page, page_size,
                          lambda r: AnnouncementOut.model_validate(r[0], from_attributes=True))


# ── 新聞 ──
@router.get('/news', response_model=Page[NewsOut])
async def news(symbol: str | None = Query(None, pattern=r'^[0-9A-Za-z]{4,6}$'),
               q: str = Query('', max_length=100), source: str | None = Query(None, max_length=100),
               page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               session: AsyncSession = Depends(get_session)):
    stmt = select(NewsItem).order_by(NewsItem.published_at.desc(), NewsItem.id)
    if symbol:
        stmt = stmt.where(NewsItem.symbols.contains([symbol.upper()]))
    if q.strip():
        stmt = stmt.where(NewsItem.title.ilike(f'%{q.strip()}%'))
    if source:
        stmt = stmt.where(NewsItem.source == source)
    return await paginate(session, stmt, page, page_size, lambda r: NewsOut.model_validate(r[0], from_attributes=True))


# ── 首頁市場動態 ──
def _pct(change: Decimal | None, close: Decimal | None) -> Decimal | None:
    if change is None or close is None or close - change <= 0:
        return None
    return (change / (close - change) * 100).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


@router.get('/market/overview', response_model=MarketOverviewOut)
async def market_overview(limit: int = Query(10, ge=1, le=50), session: AsyncSession = Depends(get_session)):
    """各市場最近交易日的漲跌家數、成交金額，以及漲幅、跌幅、成交量排行（只含公司股票，不含 ETF）。"""
    latest = dict((await session.execute(select(DailyPrice.market, func.max(DailyPrice.trade_date))
                                         .group_by(DailyPrice.market))).all())
    markets = []
    for m in ('TWSE', 'TPEX'):
        d = latest.get(m)
        if d is None:
            markets.append(MarketStatOut(market=m, up=0, down=0, unchanged=0, turnover=Decimal(0)))
            continue
        up, down, flat, turnover = (await session.execute(select(
            func.count().filter(DailyPrice.change > 0), func.count().filter(DailyPrice.change < 0),
            func.count().filter(DailyPrice.change == 0), func.coalesce(func.sum(DailyPrice.turnover), 0))
            .where(DailyPrice.market == m, DailyPrice.trade_date == d))).one()
        markets.append(MarketStatOut(market=m, trade_date=d, up=up, down=down, unchanged=flat, turnover=turnover))
    if not latest:
        return MarketOverviewOut(markets=markets, gainers=[], losers=[], most_active=[])

    on_latest = or_(*[and_(DailyPrice.market == m, DailyPrice.trade_date == d) for m, d in latest.items()])
    base = (select(DailyPrice, Stock.short_name).join(Stock, Stock.symbol == DailyPrice.symbol)
            .where(on_latest, Stock.kind == 'stock', DailyPrice.close.is_not(None)))
    prev = DailyPrice.close - DailyPrice.change
    pct = DailyPrice.change / func.nullif(prev, 0)
    priced = base.where(DailyPrice.change.is_not(None), prev > 0)

    def mover(r) -> MoverOut:
        p, name = r
        return MoverOut(symbol=p.symbol, market=p.market, name=name, close=p.close, change=p.change,
                        change_percent=_pct(p.change, p.close), volume=p.volume)

    gainers = (await session.execute(priced.order_by(pct.desc(), DailyPrice.symbol).limit(limit))).all()
    losers = (await session.execute(priced.order_by(pct.asc(), DailyPrice.symbol).limit(limit))).all()
    active = (await session.execute(base.where(DailyPrice.volume.is_not(None))
                                    .order_by(DailyPrice.volume.desc(), DailyPrice.symbol).limit(limit))).all()
    return MarketOverviewOut(trade_date=max(latest.values()), markets=markets,
                             gainers=[mover(r) for r in gainers if (r[0].change or 0) > 0],
                             losers=[mover(r) for r in losers if (r[0].change or 0) < 0],
                             most_active=[mover(r) for r in active])
