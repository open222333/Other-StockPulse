"""把 sources 解析出的資料寫入資料庫（PostgreSQL upsert）。呼叫端負責 commit。

新增的公告、新聞、三大法人、公司行動會對追蹤的會員觸發通知（src/notify.py），與資料同一個交易。
"""
import re
from datetime import date

from sqlalchemy import func, literal_column, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from src import notify
from src.market.parse import ETF_PATTERN, SYMBOL_PATTERN
from src.models import (Announcement, CorporateAction, DailyPrice, InstitutionalTrade, NewsItem, Stock,
                        new_id)

BATCH = 1000
# on conflict upsert 時判斷是新增還是更新：新增的列 xmax = 0
_INSERTED = literal_column('(xmax = 0)').label('inserted')


def _chunks(rows: list, size: int = BATCH):
    for i in range(0, len(rows), size):
        yield rows[i:i + size]


async def known_stocks(session: AsyncSession) -> dict[str, str]:
    """symbol → market"""
    return dict((await session.execute(select(Stock.symbol, Stock.market))).all())


async def upsert_stocks(session: AsyncSession, records: list[dict]) -> int:
    """公司基本資料 → stocks。同代號出現在另一市場（轉上市）時更新 market。"""
    rows = {r['symbol']: r for r in records if SYMBOL_PATTERN.match(r['symbol'])}
    for chunk in _chunks(list(rows.values())):
        stmt = insert(Stock).values([{**r, 'is_active': True} for r in chunk])
        ex = stmt.excluded
        await session.execute(stmt.on_conflict_do_update(index_elements=[Stock.symbol], set_={
            'market': ex.market, 'name': ex.name, 'short_name': ex.short_name, 'kind': ex.kind,
            'industry_code': ex.industry_code, 'industry': ex.industry,
            'listed_date': func.coalesce(ex.listed_date, Stock.listed_date),
            'is_active': True, 'updated_at': func.now()}))
    return len(rows)


async def _ensure_etfs(session: AsyncSession, market: str, records: list[dict], known: dict[str, str]) -> None:
    """行情中出現、但公司基本資料沒有的 ETF / ETN → 補建主檔（kind=etf）。其他代號（權證等）略過。"""
    new = [{'symbol': r['symbol'], 'market': market, 'kind': 'etf', 'name': r.get('name') or r['symbol'],
            'short_name': (r.get('name') or r['symbol'])[:50]}
           for r in records if r['symbol'] not in known and ETF_PATTERN.match(r['symbol'])]
    for chunk in _chunks(new):
        await session.execute(insert(Stock).values(chunk).on_conflict_do_nothing(index_elements=[Stock.symbol]))
    for r in new:
        known[r['symbol']] = market


async def upsert_prices(session: AsyncSession, market: str, trade_date: date, records: list[dict]) -> int:
    known = await known_stocks(session)
    await _ensure_etfs(session, market, records, known)
    rows = [{'symbol': r['symbol'], 'trade_date': trade_date, 'market': market,
             **{k: r[k] for k in ('open', 'high', 'low', 'close', 'change', 'volume', 'turnover', 'transactions')}}
            for r in records if r['symbol'] in known]
    rows = list({r['symbol']: r for r in rows}.values())          # 同代號重複時取最後一筆
    for chunk in _chunks(rows):
        stmt = insert(DailyPrice).values(chunk)
        ex = stmt.excluded
        await session.execute(stmt.on_conflict_do_update(
            index_elements=[DailyPrice.symbol, DailyPrice.trade_date],
            set_={c: getattr(ex, c) for c in ('market', 'open', 'high', 'low', 'close', 'change', 'volume',
                                               'turnover', 'transactions')}))
    return len(rows)


async def upsert_corporate_actions(session: AsyncSession, market: str | None, records: list[dict],
                                   source: str) -> int:
    """records：symbol、action_type（預設 dividend）、ex_date 及金額欄位。market=None 時用主檔的 market。
    只寫入主檔已有的代號。金額為空的欄位不覆蓋已有值（預告表常先公告日期、之後才補金額）。"""
    known = await known_stocks(session)
    rows = []
    for r in records:
        if r['symbol'] not in known:
            continue
        rows.append({'id': new_id('cav'), 'symbol': r['symbol'], 'market': market or known[r['symbol']],
                     'action_type': r.get('action_type', 'dividend'), 'ex_date': r['ex_date'],
                     'cash_dividend': r.get('cash_dividend'), 'stock_dividend_ratio': r.get('stock_dividend_ratio'),
                     'ratio': r.get('ratio'), 'payment_date': r.get('payment_date'),
                     'effective_date': r.get('effective_date'), 'source': source, 'note': r.get('note', '')[:200]})
    rows = list({(r['symbol'], r['action_type'], r['ex_date']): r for r in rows}.values())
    inserted: set[str] = set()
    for chunk in _chunks(rows):
        stmt = insert(CorporateAction).values(chunk)
        ex = stmt.excluded
        keep = {c: func.coalesce(getattr(ex, c), getattr(CorporateAction, c))
                for c in ('cash_dividend', 'stock_dividend_ratio', 'ratio', 'payment_date', 'effective_date')}
        res = await session.execute(stmt.on_conflict_do_update(
            constraint='uq_corporate_actions_event',
            set_={**keep, 'market': ex.market, 'source': ex.source, 'note': ex.note, 'updated_at': func.now()})
            .returning(CorporateAction.id, _INSERTED))
        inserted |= {i for i, new in res.all() if new}
    await notify.corporate_actions(session, [r for r in rows if r['id'] in inserted])
    return len(rows)


async def upsert_institutional(session: AsyncSession, market: str, trade_date: date, records: list[dict]) -> int:
    known = await known_stocks(session)
    rows = list({r['symbol']: {**r, 'trade_date': trade_date, 'market': market}
                 for r in records if r['symbol'] in known}.values())
    inserted: set[str] = set()
    for chunk in _chunks(rows):
        stmt = insert(InstitutionalTrade).values(chunk)
        ex = stmt.excluded
        res = await session.execute(stmt.on_conflict_do_update(
            index_elements=[InstitutionalTrade.symbol, InstitutionalTrade.trade_date],
            set_={c: getattr(ex, c) for c in ('market', 'foreign_net', 'trust_net', 'dealer_net', 'total_net')})
            .returning(InstitutionalTrade.symbol, _INSERTED))
        inserted |= {s for s, new in res.all() if new}
    await notify.institutional(session, [r for r in rows if r['symbol'] in inserted])   # 同日重抓不重送
    return len(rows)


async def insert_announcements(session: AsyncSession, records: list[dict]) -> list[str]:
    """已存在（source + external_id）的略過。回傳新增的 id。"""
    created: list[str] = []
    rows = [{'id': new_id('ann'), **r} for r in records]
    for chunk in _chunks(rows, 500):
        stmt = insert(Announcement).values(chunk)
        res = await session.execute(stmt.on_conflict_do_nothing(constraint='uq_announcements_external')
                                    .returning(Announcement.id))
        created += list(res.scalars())
    ids = set(created)
    await notify.announcements(session, [r for r in rows if r['id'] in ids])
    return created


_CODE = re.compile(r'(?<![0-9A-Za-z])(\d{4,6}[A-Z]?)(?![0-9A-Za-z])')


async def stock_names(session: AsyncSession) -> dict[str, str]:
    """簡稱 → 代號（只取 2 字以上的公司股票簡稱，用來從新聞標題辨識相關個股）。"""
    rows = (await session.execute(select(Stock.short_name, Stock.symbol)
                                  .where(Stock.kind == 'stock', func.length(Stock.short_name) >= 2))).all()
    return dict(rows)


def tag_symbols(text: str, known: dict[str, str] | set[str], names: dict[str, str]) -> list[str]:
    found = {c for c in _CODE.findall(text) if c in known}
    found |= {sym for name, sym in names.items() if name in text}
    return sorted(found)


async def insert_news(session: AsyncSession, records: list[dict]) -> list[str]:
    """同一網址只存一次（已存在的略過）。symbols 未提供時依標題、摘要辨識。回傳新增的 id。"""
    if not records:
        return []
    known = await known_stocks(session)
    names = await stock_names(session)
    created: list[str] = []
    rows = []
    for r in records:
        symbols = r.get('symbols')
        if symbols is None:
            symbols = tag_symbols(f"{r['title']} {r.get('summary', '')}", known, names)
        rows.append({'id': new_id('nws'), 'source': r['source'][:100], 'url': r['url'], 'title': r['title'],
                     'summary': r.get('summary', '')[:1000], 'symbols': [s for s in symbols if s in known],
                     'published_at': r['published_at']})
    rows = list({r['url']: r for r in rows}.values())            # 同一批重複網址只留一筆
    for chunk in _chunks(rows, 500):
        res = await session.execute(insert(NewsItem).values(chunk)
                                    .on_conflict_do_nothing(index_elements=[NewsItem.url]).returning(NewsItem.id))
        created += list(res.scalars())
    ids = set(created)
    await notify.news(session, [r for r in rows if r['id'] in ids])
    return created
