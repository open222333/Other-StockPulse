"""測試用的假資料來源：依網址回傳範例 JSON（欄位名稱、格式比照官方 OpenAPI 實際回應）。"""
import json

from src.market import jobs
from src.market.fetcher import FetchError


class FakeFetcher:
    def __init__(self, responses: dict | None = None):
        self.responses = dict(responses if responses is not None else default_responses())
        self.calls: list[tuple[str, dict | None]] = []

    async def get_json(self, url, params=None):
        self.calls.append((url, params))
        if url not in self.responses:
            raise FetchError(f'HTTP 404：{url}')
        value = self.responses[url]
        if isinstance(value, Exception):
            raise value
        return json.loads(json.dumps(value))

    async def get_bytes(self, url, params=None):
        self.calls.append((url, params))
        value = self.responses.get(url)
        if value is None:
            raise FetchError(f'HTTP 404：{url}')
        return value if isinstance(value, bytes) else json.dumps(value).encode()

    async def aclose(self):
        pass


TWSE_COMPANIES = [
    {'出表日期': '1151212', '公司代號': '2330', '公司名稱': '台灣積體電路製造股份有限公司', '公司簡稱': '台積電',
     '產業別': '24', '上市日期': '19940905', '普通股每股面額': '   10.0000元'},
    {'出表日期': '1151212', '公司代號': '1101', '公司名稱': '台灣水泥股份有限公司', '公司簡稱': '台泥',
     '產業別': '01', '上市日期': '19620209'},
]
TPEX_COMPANIES = [
    {'Date': '1151212', 'SecuritiesCompanyCode': '6488', 'CompanyName': '環球晶圓股份有限公司',
     'CompanyAbbreviation': '環球晶', 'SecuritiesIndustryCode': '24', 'DateOfListing': '20150925'},
    {'Date': '1151212', 'SecuritiesCompanyCode': '8069', 'CompanyName': '元太科技工業股份有限公司',
     'CompanyAbbreviation': '元太', 'SecuritiesIndustryCode': '26'},
]
TWSE_QUOTES = [
    {'Date': '1151211', 'Code': '2330', 'Name': '台積電', 'TradeVolume': '25,000,000', 'TradeValue': '15300000000',
     'OpeningPrice': '610.00', 'HighestPrice': '615.00', 'LowestPrice': '605.00', 'ClosingPrice': '612.00',
     'Change': '7.0000', 'Transaction': '45000'},
    {'Date': '1151211', 'Code': '1101', 'Name': '台泥', 'TradeVolume': '9000000', 'TradeValue': '300000000',
     'OpeningPrice': '33.50', 'HighestPrice': '33.60', 'LowestPrice': '32.90', 'ClosingPrice': '33.00',
     'Change': '-0.5000', 'Transaction': '5000'},
    {'Date': '1151211', 'Code': '00401A', 'Name': '主動摩根台灣鑫收', 'TradeVolume': '17179851',
     'TradeValue': '184105813', 'OpeningPrice': '10.83', 'HighestPrice': '10.86', 'LowestPrice': '10.64',
     'ClosingPrice': '10.68', 'Change': '-0.5500', 'Transaction': '3957'},
    {'Date': '1151211', 'Code': '031234', 'Name': '某某權證', 'TradeVolume': '1000', 'TradeValue': '500',
     'OpeningPrice': '0.50', 'HighestPrice': '0.50', 'LowestPrice': '0.50', 'ClosingPrice': '0.50',
     'Change': '0.0000', 'Transaction': '1'},
]
TPEX_QUOTES = [
    {'Date': '1151211', 'SecuritiesCompanyCode': '6488', 'CompanyName': '環球晶', 'Close': '420.50',
     'Change': '+5.50', 'Open': '416.00', 'High': '421.00', 'Low': '414.00', 'TradingShares': '1,200,000',
     'TransactionAmount': '503000000', 'TransactionNumber': '3000'},
    {'Date': '1151211', 'SecuritiesCompanyCode': '8069', 'CompanyName': '元太', 'Close': '---',
     'Change': '---', 'Open': '---', 'High': '---', 'Low': '---', 'TradingShares': '0',
     'TransactionAmount': '0', 'TransactionNumber': '0'},
]
TWSE_EXRIGHTS = [
    {'Date': '1151218', 'Code': '2330', 'Name': '台積電', 'Exdividend': '息', 'StockDividendRatio': '',
     'SubscriptionRatio': '', 'SubscriptionPricePerShare': '', 'CashDividend': '5.000000', 'SharesOffered': '',
     'SharesEmpOwner': '', 'SharesholderOwner': '', 'StockHoldingRatio': ''},
    {'Date': '1151214', 'Code': '00401A', 'Name': '主動摩根台灣鑫收', 'Exdividend': '息', 'StockDividendRatio': '',
     'CashDividend': '0.133000'},
    {'Date': '1151216', 'Code': '9999', 'Name': '不在主檔', 'Exdividend': '息', 'CashDividend': '1.0'},
]
TPEX_EXRIGHTS = [
    {'Date': '1151212', 'SecuritiesCompanyCode': '6488', 'CompanyName': '環球晶',
     'ExRrightsExDividendDate': '1151222', 'CashDividend': '4.5', 'StockDividend': ''},
]
TWSE_T86 = {
    'stat': 'OK', 'date': '20261211',
    'fields': ['證券代號', '證券名稱', '外陸資買進股數(不含外資自營商)', '外陸資賣出股數(不含外資自營商)',
               '外陸資買賣超股數(不含外資自營商)', '外資自營商買進股數', '外資自營商賣出股數', '外資自營商買賣超股數',
               '投信買進股數', '投信賣出股數', '投信買賣超股數', '自營商買賣超股數', '自營商買進股數(自行買賣)',
               '自營商賣出股數(自行買賣)', '自營商買賣超股數(自行買賣)', '自營商買進股數(避險)', '自營商賣出股數(避險)',
               '自營商買賣超股數(避險)', '三大法人買賣超股數'],
    'data': [
        ['2330  ', '台積電', '10,000,000', '4,000,000', '6,000,000', '0', '0', '100', '500,000', '200,000',
         '300,000', '-50,000', '0', '0', '-30,000', '0', '0', '-20,000', '6,250,100'],
        ['1101  ', '台泥', '0', '1,000', '-1,000', '0', '0', '0', '0', '0', '0', '0', '0', '0', '0', '0', '0', '0',
         '-1,000'],
    ],
}
TPEX_3INSTI = [
    {'Date': '1151211', 'SecuritiesCompanyCode': '6488', 'CompanyName': '環球晶',
     ' ForeignInvestorsIncludeMainlandAreaInvestors(ForeignDealersExcluded)-TotalBuy': '300,000',
     'ForeignInvestorsIncludeMainlandAreaInvestors(ForeignDealersExcluded)-Difference': '200,000',
     'ForeignDealers-Difference': '1,000',
     'ForeignInvestorsIncludeMainlandAreaInvestors-Difference': '201,000',
     'SecuritiesInvestmentTrustCompanies-Difference': '-10,000',
     'Dealers(Proprietary)-Difference': '3,000', 'Dealers(Hedge)-Difference': '2,000',
     'Dealers-Difference': '5,000', 'TotalDifference': '196,000'},
]
TWSE_ANNOUNCEMENTS = [
    {'出表日期': '1151213', '發言日期': '1151212', '發言時間': '201843', '公司代號': '2330', '公司名稱': '台積電',
     '主旨 ': '本公司董事會決議股利分派', '符合條款': '第14款', '事實發生日': '1151212', '說明': '1.董事會決議日期：115/12/12'},
]
TPEX_ANNOUNCEMENTS = [
    {'Date': '1151213', 'SecuritiesCompanyCode': '6488', 'CompanyName': '環球晶',
     'Subject': '公告本公司取得機器設備', 'DateOfAnnouncement': '1151212', 'TimeOfAnnouncement': '173000',
     'Description': '1.標的物之名稱：機器設備'},
]
RSS = '''<?xml version="1.0" encoding="UTF-8"?><rss version="2.0"><channel><title>財經</title>
<item><title>台積電法說會釋出樂觀展望</title><link>https://news.example.com/a/1</link>
<description>&lt;p&gt;2330 台積電今日舉行法說會…&lt;/p&gt;</description><pubDate>Fri, 11 Dec 2026 08:00:00 GMT</pubDate></item>
<item><title>環球晶擴產</title><link>https://news.example.com/a/2</link><description>擴產計畫</description></item>
<item><title>無連結</title></item>
</channel></rss>'''.encode()
FEED_URL = 'https://news.example.com/rss'


def default_responses() -> dict:
    return {
        jobs.STOCKS_URLS['TWSE']: TWSE_COMPANIES, jobs.STOCKS_URLS['TPEX']: TPEX_COMPANIES,
        jobs.PRICES_URLS['TWSE']: TWSE_QUOTES, jobs.PRICES_URLS['TPEX']: TPEX_QUOTES,
        jobs.EXRIGHTS_URLS['TWSE']: TWSE_EXRIGHTS, jobs.EXRIGHTS_URLS['TPEX']: TPEX_EXRIGHTS,
        jobs.INSTITUTIONAL_URLS['TWSE']: TWSE_T86, jobs.INSTITUTIONAL_URLS['TPEX']: TPEX_3INSTI,
        jobs.ANNOUNCEMENT_URLS['TWSE']: TWSE_ANNOUNCEMENTS, jobs.ANNOUNCEMENT_URLS['TPEX']: TPEX_ANNOUNCEMENTS,
        FEED_URL: RSS,
    }
