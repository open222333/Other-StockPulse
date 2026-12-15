"""台股資料解析（單元測試，不需資料庫）。"""
from datetime import date, datetime, time
from decimal import Decimal

import pytest

from src.market import sources
from src.market.parse import dec, find_key, hms, industry_name, intval, roc_date
from tests import fakes


def test_roc_date_formats():
    assert roc_date('1151211') == date(2026, 12, 11)
    assert roc_date('991231') == date(2010, 12, 31)
    assert roc_date('115/12/11') == date(2026, 12, 11)
    assert roc_date('20261211') == date(2026, 12, 11)
    assert roc_date('2026-12-11') == date(2026, 12, 11)
    assert roc_date('') is None and roc_date(None) is None
    with pytest.raises(ValueError):
        roc_date('abc')


def test_numbers():
    assert dec('1,234.50') == Decimal('1234.50')
    assert dec('+0.50') == Decimal('0.50')
    assert dec('   10.0000元') == Decimal('10.0000')
    for empty in ('', '--', '---', 'X', '除息', None):
        assert dec(empty) is None
    assert intval('25,000,000') == 25_000_000
    assert hms('201843') == time(20, 18, 43) and hms('') == time(0, 0)


def test_find_key_prefers_shortest():
    keys = ['dealers(hedge)-difference', 'dealers-difference', 'foreigndealers-difference']
    assert find_key(keys, all_of=('dealer',), any_of=('difference',), none_of=('foreign',)) == 'dealers-difference'


def test_industry():
    assert industry_name('24') == '半導體業' and industry_name('1') == '水泥工業' and industry_name('') is None


def test_parse_companies_both_markets():
    twse = sources.parse_companies(fakes.TWSE_COMPANIES, 'TWSE')
    assert twse[0] == {'symbol': '2330', 'market': 'TWSE', 'kind': 'stock', 'name': '台灣積體電路製造股份有限公司',
                       'short_name': '台積電', 'industry_code': '24', 'industry': '半導體業',
                       'listed_date': date(1994, 9, 5)}
    tpex = sources.parse_companies(fakes.TPEX_COMPANIES, 'TPEX')
    assert tpex[0]['short_name'] == '環球晶' and tpex[0]['listed_date'] == date(2015, 9, 25)
    assert tpex[1]['listed_date'] is None and tpex[1]['industry'] == '光電業'
    with pytest.raises(ValueError, match='公司代號'):
        sources.parse_companies([{'foo': 'bar'}], 'TWSE')


def test_parse_quotes():
    d, rows = sources.parse_quotes(fakes.TWSE_QUOTES, 'TWSE')
    assert d == date(2026, 12, 11)
    assert rows[0]['close'] == Decimal('612.00') and rows[0]['volume'] == 25_000_000
    assert rows[1]['change'] == Decimal('-0.5000')
    d, rows = sources.parse_quotes(fakes.TPEX_QUOTES, 'TPEX')
    assert rows[0]['change'] == Decimal('5.50') and rows[0]['turnover'] == Decimal('503000000')
    assert rows[1]['close'] is None                       # 當日無成交
    assert sources.parse_quotes([], 'TWSE') == (None, [])
    bad = [dict(fakes.TWSE_QUOTES[0]), {**fakes.TWSE_QUOTES[1], 'Date': '1151210'}]
    with pytest.raises(ValueError, match='不同日期'):
        sources.parse_quotes(bad, 'TWSE')


def test_parse_exrights():
    rows = sources.parse_exrights(fakes.TWSE_EXRIGHTS)
    assert rows[0] == {'symbol': '2330', 'name': '台積電', 'ex_date': date(2026, 12, 18),
                       'cash_dividend': Decimal('5.000000'), 'stock_dividend_ratio': None, 'note': '除息'}
    tpex = sources.parse_exrights(fakes.TPEX_EXRIGHTS)
    assert tpex[0]['ex_date'] == date(2026, 12, 22)        # 用除權息日，不是出表日期
    assert tpex[0]['cash_dividend'] == Decimal('4.5')


def test_parse_t86():
    d, rows = sources.parse_twse_t86(fakes.TWSE_T86)
    assert d == date(2026, 12, 11)
    assert rows[0] == {'symbol': '2330', 'foreign_net': 6_000_100, 'trust_net': 300_000, 'dealer_net': -50_000,
                       'total_net': 6_250_100}
    assert sources.parse_twse_t86({'stat': '很抱歉，沒有符合條件的資料!'}) == (None, [])


def test_parse_tpex_3insti_with_messy_keys():
    d, rows = sources.parse_tpex_3insti(fakes.TPEX_3INSTI)
    assert d == date(2026, 12, 11)
    assert rows[0] == {'symbol': '6488', 'foreign_net': 201_000, 'trust_net': -10_000, 'dealer_net': 5_000,
                       'total_net': 196_000}
    with pytest.raises(ValueError, match='欄位不符'):
        sources.parse_tpex_3insti([{'SecuritiesCompanyCode': '6488', 'Foo': '1'}])


def test_parse_announcements():
    rows = sources.parse_announcements(fakes.TWSE_ANNOUNCEMENTS, 'twse_mops')
    a = rows[0]
    assert a['title'] == '本公司董事會決議股利分派'              # 官方欄位「主旨 」有多餘空白
    assert a['published_at'].isoformat() == '2026-12-12T20:18:43+08:00'
    assert a['fact_date'] == date(2026, 12, 12) and a['clause'] == '第14款'
    assert rows == sources.parse_announcements(fakes.TWSE_ANNOUNCEMENTS, 'twse_mops')  # external_id 穩定
    t = sources.parse_announcements(fakes.TPEX_ANNOUNCEMENTS, 'tpex_mops')[0]
    assert t['symbol'] == '6488' and t['published_at'].isoformat() == '2026-12-12T17:30:00+08:00'


def test_parse_feed_rss_and_atom():
    items = sources.parse_feed(fakes.RSS, '測試新聞')
    assert [i['url'] for i in items] == ['https://news.example.com/a/1', 'https://news.example.com/a/2']
    assert items[0]['summary'] == '2330 台積電今日舉行法說會…'      # 去掉 HTML
    assert isinstance(items[0]['published_at'], datetime)
    atom = b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Hello</title>
    <link href="https://x.example.com/1"/><updated>2026-12-11T01:00:00Z</updated><summary>s</summary></entry></feed>'''
    [e] = sources.parse_feed(atom, 'atom')
    assert e['url'] == 'https://x.example.com/1' and e['published_at'].year == 2026
    with pytest.raises(ValueError):
        sources.parse_feed(b'not xml', 'x')
