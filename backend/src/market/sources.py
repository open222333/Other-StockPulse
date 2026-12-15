"""官方資料 → 統一格式的 dict。只做解析，不碰資料庫（方便以範例 JSON 測試）。

證交所 OpenAPI 多用中文欄位，櫃買 OpenAPI 多用英文欄位（部分欄位名稱有多餘空白），
所以每個欄位列出兩邊可能的名稱（正規化後：去空白、小寫），找不到必要欄位時拋 ValueError 並列出實際欄位，
方便從後台「爬蟲狀態」看出官方改版。
"""
import hashlib
import html
import re
from datetime import UTC, date, datetime
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

from src.market.parse import (dec, find_key, hms, industry_name, intval, norm_row, pick, roc_date,
                              taipei_datetime)


def _require(value, field: str, row: dict):
    if value in (None, ''):
        raise ValueError(f'找不到欄位「{field}」，實際欄位：{", ".join(list(row)[:30])}')
    return value


def _rows(payload) -> list[dict]:
    if not isinstance(payload, list):
        raise ValueError(f'預期為 JSON 陣列，收到 {type(payload).__name__}')
    return [norm_row(r) for r in payload if isinstance(r, dict)]


# ── 股票主檔（t187ap03_L / mopsfin_t187ap03_O）──
def parse_companies(payload, market: str) -> list[dict]:
    out = []
    for row in _rows(payload):
        symbol = str(_require(pick(row, '公司代號', 'securitiescompanycode'), '公司代號', row)).strip()
        code = pick(row, '產業別', 'securitiesindustrycode')
        listed = pick(row, '上市日期', '上櫃日期', 'dateoflisting', 'listingdate', 'dateoflistingontpex')
        try:
            listed_date = roc_date(listed)
        except ValueError:
            listed_date = None
        out.append({
            'symbol': symbol.upper(), 'market': market, 'kind': 'stock',
            'name': (pick(row, '公司名稱', 'companyname') or '')[:100],
            'short_name': (pick(row, '公司簡稱', 'companyabbreviation') or '')[:50],
            'industry_code': (code or None) and str(code).strip()[:8],
            'industry': industry_name(code),
            'listed_date': listed_date,
        })
    return out


# ── 每日收盤行情（STOCK_DAY_ALL / tpex_mainboard_daily_close_quotes）──
def parse_quotes(payload, market: str) -> tuple[date | None, list[dict]]:
    """回傳 (交易日, 行情)。官方每筆都帶相同的 Date；空陣列（非交易日或尚未更新）回 (None, [])。"""
    rows = _rows(payload)
    trade_date = None
    out = []
    for row in rows:
        d = roc_date(_require(pick(row, 'date', '日期', '資料日期'), 'Date', row))
        if trade_date is None:
            trade_date = d
        elif d != trade_date:
            raise ValueError(f'同一份行情有不同日期：{trade_date} / {d}')
        symbol = str(_require(pick(row, 'code', 'securitiescompanycode', '證券代號'), 'Code', row)).strip().upper()
        out.append({
            'symbol': symbol,
            'name': (pick(row, 'name', 'companyname', '證券名稱') or '')[:100],
            'open': dec(pick(row, 'openingprice', 'open')),
            'high': dec(pick(row, 'highestprice', 'high')),
            'low': dec(pick(row, 'lowestprice', 'low')),
            'close': dec(pick(row, 'closingprice', 'close')),
            'change': dec(pick(row, 'change')),
            'volume': intval(pick(row, 'tradevolume', 'tradingshares')),
            'turnover': dec(pick(row, 'tradevalue', 'transactionamount')),
            'transactions': intval(pick(row, 'transaction', 'transactionnumber')),
        })
    return trade_date, out


# ── 除權除息預告（TWT48U_ALL / tpex_exright_prepost）──
def parse_exrights(payload) -> list[dict]:
    out = []
    for row in _rows(payload):
        keys = list(row)
        symbol = _require(pick(row, 'code', 'securitiescompanycode', '股票代號', '證券代號'), 'Code', row)
        # 櫃買另有除權息日欄位（Date 為出表日期）；證交所 TWT48U 的 Date 即除權息日
        date_key = (find_key(keys, all_of=('ex',), any_of=('date', '日期'), none_of=('payment', '發放'))
                    or find_key(keys, any_of=('除權息日', '除權除息日'))
                    or ('date' if 'date' in row else None))
        ex_date = roc_date(_require(row.get(date_key) if date_key else None, '除權息日', row))
        cash_key = find_key(keys, any_of=('cashdividend', '現金股利', '息值'))
        stock_key = find_key(keys, any_of=('stockdividendratio', 'stockdividend', '無償配股率', '權值'))
        kind = str(pick(row, 'exdividend', '除權息', 'exrightsexdividend') or '').strip()
        out.append({
            'symbol': str(symbol).strip().upper(),
            'name': (pick(row, 'name', 'companyname', '名稱') or '')[:100],
            'ex_date': ex_date,
            'cash_dividend': dec(row.get(cash_key)) if cash_key else None,
            'stock_dividend_ratio': dec(row.get(stock_key)) if stock_key else None,
            'note': f'除{kind}' if kind in ('權', '息', '權息') else kind[:200],
        })
    return out


# ── 三大法人：證交所 T86（rwd JSON：fields + data）──
def parse_twse_t86(payload) -> tuple[date | None, list[dict]]:
    if not isinstance(payload, dict):
        raise ValueError('T86 回應格式不符')
    if payload.get('stat') != 'OK' or not payload.get('data'):
        return None, []                                  # 非交易日 / 尚未公布
    fields = [re.sub(r'\s+', '', f) for f in payload.get('fields', [])]

    def idx(pred, label):
        for i, f in enumerate(fields):
            if pred(f):
                return i
        raise ValueError(f'T86 找不到欄位「{label}」，實際欄位：{", ".join(fields)}')

    i_code = idx(lambda f: f == '證券代號', '證券代號')
    i_foreign = idx(lambda f: f.startswith(('外陸資買賣超', '外資買賣超')), '外陸資買賣超股數')
    i_fdealer = next((i for i, f in enumerate(fields) if f.startswith('外資自營商買賣超')), None)
    i_trust = idx(lambda f: f.startswith('投信買賣超'), '投信買賣超股數')
    dealer_exact = next((i for i, f in enumerate(fields) if f == '自營商買賣超股數'), None)
    dealer_parts = [i for i, f in enumerate(fields) if f.startswith('自營商買賣超股數(')]
    i_total = idx(lambda f: f.startswith('三大法人買賣超'), '三大法人買賣超股數')
    trade_date = roc_date(payload.get('date'))
    out = []
    for r in payload['data']:
        def v(i):
            return intval(r[i]) or 0
        dealer = v(dealer_exact) if dealer_exact is not None else sum(v(i) for i in dealer_parts)
        out.append({'symbol': str(r[i_code]).strip().upper(),
                    'foreign_net': v(i_foreign) + (v(i_fdealer) if i_fdealer is not None else 0),
                    'trust_net': v(i_trust), 'dealer_net': dealer, 'total_net': v(i_total)})
    return trade_date, out


# ── 三大法人：櫃買 tpex_3insti_daily_trading（英文欄位，名稱有空白差異）──
def parse_tpex_3insti(payload) -> tuple[date | None, list[dict]]:
    rows = _rows(payload)
    if not rows:
        return None, []
    keys = list(rows[0])
    k_code = _require('securitiescompanycode' if 'securitiescompanycode' in rows[0] else
                      find_key(keys, any_of=('code', '代號')), 'SecuritiesCompanyCode', rows[0])
    k_date = 'date' if 'date' in rows[0] else find_key(keys, any_of=('date', '日期'))
    diff = ('difference', 'net', '買賣超')
    k_foreign = find_key(keys, all_of=('foreign',), any_of=diff, none_of=('dealer', 'total'))
    k_foreign_ex = find_key(keys, all_of=('foreign', 'excluded'), any_of=diff)
    k_foreign_dealer = find_key(keys, all_of=('foreigndealer',), any_of=diff)
    k_trust = find_key(keys, all_of=('investmenttrust',), any_of=diff, none_of=('total',))
    k_dealer = find_key(keys, all_of=('dealer',), any_of=diff, none_of=('foreign', 'total'))
    k_total = find_key(keys, all_of=('total',), any_of=diff, none_of=('buy', 'sell', 'foreign', 'trust'))
    if not (k_foreign or k_foreign_ex) or not k_trust or not k_dealer:
        raise ValueError(f'櫃買三大法人欄位不符，實際欄位：{", ".join(keys)}')
    trade_date = None
    out = []
    for row in rows:
        if k_date and row.get(k_date):
            trade_date = trade_date or roc_date(row[k_date])
        foreign = (intval(row.get(k_foreign)) if k_foreign else
                   (intval(row.get(k_foreign_ex)) or 0) + (intval(row.get(k_foreign_dealer)) or 0)) or 0
        trust = intval(row.get(k_trust)) or 0
        dealer = intval(row.get(k_dealer)) or 0
        total = intval(row.get(k_total)) if k_total else None
        out.append({'symbol': str(row[k_code]).strip().upper(), 'foreign_net': foreign, 'trust_net': trust,
                    'dealer_net': dealer, 'total_net': total if total is not None else foreign + trust + dealer})
    return trade_date, out


# ── 重大訊息（t187ap04_L / mopsfin_t187ap04_O）──
def parse_announcements(payload, source: str) -> list[dict]:
    out = []
    for row in _rows(payload):
        keys = list(row)
        symbol = pick(row, '公司代號', 'securitiescompanycode', 'companycode', 'code')
        title = pick(row, '主旨', 'subject') or row.get(find_key(keys, any_of=('subject', '主旨')) or '')
        title = _require(title, '主旨', row)
        d_key = ('發言日期' if '發言日期' in row else
                 find_key(keys, any_of=('dateofannouncement', 'announcementdate', 'spokesmandate', '發言日期'))
                 or ('出表日期' if '出表日期' in row else 'date'))
        day = roc_date(_require(row.get(d_key), '發言日期', row))
        t_key = '發言時間' if '發言時間' in row else find_key(keys, any_of=('time', '時間'))
        published = taipei_datetime(day, hms(row.get(t_key)) if t_key else None)
        fact_key = '事實發生日' if '事實發生日' in row else find_key(keys, any_of=('dateofoccurrence', 'factdate'))
        try:
            fact_date = roc_date(row.get(fact_key)) if fact_key else None
        except ValueError:
            fact_date = None
        content = pick(row, '說明', 'description', 'explanation', 'content') or ''
        sym = str(symbol).strip().upper() if symbol else None
        digest = hashlib.sha1(f'{sym}|{published.isoformat()}|{title}'.encode()).hexdigest()[:16]
        out.append({
            'source': source, 'external_id': f'{sym or "-"}-{published:%Y%m%d%H%M%S}-{digest}',
            'symbol': sym, 'company_name': (pick(row, '公司名稱', 'companyname') or '')[:100],
            'title': str(title)[:500], 'content': str(content)[:20000],
            'clause': str(pick(row, '符合條款', 'clause', 'article') or '')[:100],
            'fact_date': fact_date, 'published_at': published,
        })
    return out


# ── 新聞 RSS / Atom ──
_TAG = re.compile(r'<[^>]+>')
ATOM = '{http://www.w3.org/2005/Atom}'


def _text(el) -> str:
    return (el.text or '').strip() if el is not None else ''


def _clean(s: str, limit: int) -> str:
    s = html.unescape(_TAG.sub(' ', html.unescape(s)))
    s = re.sub(r'\s+', ' ', s).strip()
    return s if len(s) <= limit else s[:limit - 1] + '…'


def _when(s: str) -> datetime | None:
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(s.replace('Z', '+00:00'))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=UTC)


def parse_feed(raw: bytes, source: str, summary_limit: int = 300) -> list[dict]:
    """RSS 2.0 / Atom → 新聞（只取標題、摘要、連結、時間；不抓全文）。"""
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as e:
        raise ValueError(f'RSS 解析失敗：{e}') from None
    out = []
    now = datetime.now(UTC)
    for item in root.iter('item'):
        link = _text(item.find('link')) or _text(item.find('guid'))
        title = _clean(_text(item.find('title')), 500)
        if not link.startswith(('http://', 'https://')) or not title:
            continue
        out.append({'source': source, 'url': link[:2000], 'title': title,
                    'summary': _clean(_text(item.find('description')), summary_limit),
                    'published_at': _when(_text(item.find('pubDate'))) or now})
    for entry in root.iter(f'{ATOM}entry'):
        link_el = next((l for l in entry.findall(f'{ATOM}link') if l.get('rel', 'alternate') == 'alternate'), None)
        link = (link_el.get('href') or '') if link_el is not None else ''
        title = _clean(_text(entry.find(f'{ATOM}title')), 500)
        if not link.startswith(('http://', 'https://')) or not title:
            continue
        summary = _text(entry.find(f'{ATOM}summary')) or _text(entry.find(f'{ATOM}content'))
        when = _text(entry.find(f'{ATOM}published')) or _text(entry.find(f'{ATOM}updated'))
        out.append({'source': source, 'url': link[:2000], 'title': title,
                    'summary': _clean(summary, summary_limit), 'published_at': _when(when) or now})
    return out
