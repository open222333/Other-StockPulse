"""追蹤通知：資料寫入時，對「把該股票加入自選股」的會員觸發 webhook 事件。

由 market/importers.py 在寫入新資料後呼叫（排程爬蟲與外部推送都經過 importers），
與資料在同一個交易：資料沒寫成功就不會產生推送。只對「新增」的資料通知，重複匯入不會重送。
"""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from src.models import Stock, WatchlistItem
from src.webhooks.outbound import dispatch


async def watchers(session: AsyncSession, symbols: set[str]) -> dict[str, list[str]]:
    """symbol → 追蹤的 user id"""
    if not symbols:
        return {}
    out: dict[str, list[str]] = defaultdict(list)
    for uid, sym in (await session.execute(select(WatchlistItem.user_id, WatchlistItem.symbol)
                                           .where(WatchlistItem.symbol.in_(symbols)))).all():
        out[sym].append(uid)
    return out


async def _names(session: AsyncSession, symbols: set[str]) -> dict[str, tuple[str, str]]:
    rows = (await session.execute(select(Stock.symbol, Stock.market, Stock.short_name)
                                  .where(Stock.symbol.in_(symbols)))).all()
    return {s: (m, n) for s, m, n in rows}


def _iso(v: date | datetime | None) -> str | None:
    return v.isoformat() if v else None


def _ratio(v) -> str | None:
    """與資料庫 NUMERIC(18, 8) 及公開 API 的輸出一致（例如 "5.00000000"）。"""
    return None if v is None else format(Decimal(v).quantize(Decimal('0.00000001')), 'f')


async def announcements(session: AsyncSession, rows: list[dict]) -> int:
    """rows：新增的公告（含 id、symbol、title、url、published_at、source、company_name）。"""
    by_sym = defaultdict(list)
    for r in rows:
        if r.get('symbol'):
            by_sym[r['symbol']].append(r)
    w = await watchers(session, set(by_sym))
    names = await _names(session, set(w))
    n = 0
    for sym, users in w.items():
        market, name = names.get(sym, ('', ''))
        for r in by_sym[sym]:
            n += await dispatch(session, 'announcement.created', {
                'symbol': sym, 'market': market, 'name': name or r.get('company_name', ''),
                'announcement': {'id': r['id'], 'title': r['title'], 'url': r.get('url'),
                                 'published_at': _iso(r['published_at']), 'source': r['source']},
                'stock_url': f'/stocks/{sym}'}, user_ids=users)
    return n


async def news(session: AsyncSession, rows: list[dict]) -> int:
    """rows：新增的新聞（含 id、symbols、title、url、summary、published_at、source）。一則新聞對每位會員只送一次。"""
    syms = {s for r in rows for s in r.get('symbols') or []}
    w = await watchers(session, syms)
    if not w:
        return 0
    names = await _names(session, set(w))
    n = 0
    for r in rows:
        users: dict[str, list[str]] = defaultdict(list)          # user → 此新聞中他追蹤的代號
        for s in r.get('symbols') or []:
            for u in w.get(s, []):
                users[u].append(s)
        groups: dict[tuple[str, ...], list[str]] = defaultdict(list)   # 相同代號組合的會員一起送
        for u, ss in users.items():
            groups[tuple(sorted(ss))].append(u)
        for ss, us in groups.items():
            n += await dispatch(session, 'news.created', {
                'symbols': [{'symbol': s, 'market': names.get(s, ('', ''))[0], 'name': names.get(s, ('', ''))[1]}
                            for s in ss],
                'news': {'id': r['id'], 'title': r['title'], 'summary': r.get('summary', ''), 'url': r['url'],
                         'published_at': _iso(r['published_at']), 'source': r['source']}}, user_ids=us)
    return n


async def institutional(session: AsyncSession, rows: list[dict]) -> int:
    """rows：新增的三大法人資料（每檔每日一筆；同日重抓不重送）。股數，正 = 買超。"""
    by_sym = {r['symbol']: r for r in rows}
    w = await watchers(session, set(by_sym))
    names = await _names(session, set(w))
    n = 0
    for sym, users in w.items():
        r = by_sym[sym]
        market, name = names.get(sym, (r['market'], ''))
        n += await dispatch(session, 'institutional.changed', {
            'symbol': sym, 'market': market, 'name': name, 'trade_date': _iso(r['trade_date']),
            'foreign_net': r['foreign_net'], 'trust_net': r['trust_net'], 'dealer_net': r['dealer_net'],
            'total_net': r['total_net'], 'unit': 'shares', 'stock_url': f'/stocks/{sym}'}, user_ids=users)
    return n


async def corporate_actions(session: AsyncSession, rows: list[dict]) -> int:
    """rows：新增的除權息 / 分割 / 減資（之後補上金額的更新不重送）。"""
    by_sym = defaultdict(list)
    for r in rows:
        by_sym[r['symbol']].append(r)
    w = await watchers(session, set(by_sym))
    names = await _names(session, set(w))
    n = 0
    for sym, users in w.items():
        market, name = names.get(sym, ('', ''))
        for r in by_sym[sym]:
            n += await dispatch(session, 'corporate_action.created', {
                'symbol': sym, 'market': market, 'name': name, 'action_type': r['action_type'],
                'ex_date': _iso(r['ex_date']), 'cash_dividend': _ratio(r.get('cash_dividend')),
                'stock_dividend_ratio': _ratio(r.get('stock_dividend_ratio')), 'ratio': _ratio(r.get('ratio')),
                'payment_date': _iso(r.get('payment_date')), 'effective_date': _iso(r.get('effective_date')),
                'stock_url': f'/stocks/{sym}'}, user_ids=users)
    return n
