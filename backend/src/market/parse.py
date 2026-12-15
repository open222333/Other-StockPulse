"""官方資料常見格式的解析工具：民國日期、含逗號 / 符號的數字、欄位名稱不一致。"""
import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo

TAIPEI = ZoneInfo('Asia/Taipei')

_EMPTY = {'', '-', '--', '---', 'x', 'X', 'N/A', 'n/a', '除權', '除息', '除權息'}


def roc_date(value) -> date | None:
    """'1151211'、'115/12/11'、'20261211'、'2026-12-11'、'2026/12/11' → date；空值回 None。"""
    s = str(value or '').strip()
    if not s:
        return None
    parts = re.split(r'[/\-.]', s)
    try:
        if len(parts) == 3:
            y, m, d = (int(p) for p in parts)
        elif s.isdigit() and len(s) == 8:
            y, m, d = int(s[:4]), int(s[4:6]), int(s[6:])
        elif s.isdigit() and len(s) in (6, 7):
            y, m, d = int(s[:-4]), int(s[-4:-2]), int(s[-2:])
        else:
            raise ValueError
        if y < 1911:
            y += 1911
        return date(y, m, d)
    except ValueError:
        raise ValueError(f'無法解析日期：{s!r}') from None


def hms(value) -> time:
    """'201843' / '20:18:43' → time；空值為 00:00:00。"""
    s = re.sub(r'\D', '', str(value or ''))
    if not s:
        return time(0, 0)
    s = s.zfill(6)[-6:]
    return time(int(s[:2]) % 24, int(s[2:4]) % 60, int(s[4:]) % 60)


def taipei_datetime(d: date, t: time | None = None) -> datetime:
    return datetime.combine(d, t or time(0, 0), tzinfo=TAIPEI)


def dec(value) -> Decimal | None:
    """'1,234.50'、'+0.50'、' 10.0000元' → Decimal；'--'、'X'、空白等無資料標記回 None。"""
    if value is None:
        return None
    if isinstance(value, (int, Decimal)):
        return Decimal(value)
    s = str(value).replace(',', '').replace('元', '').replace('　', '').strip()
    if s in _EMPTY:
        return None
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    return d if d.is_finite() else None


def intval(value) -> int | None:
    d = dec(value)
    return int(d) if d is not None else None


def norm_key(key: str) -> str:
    """欄位名稱正規化：去空白、轉小寫（櫃買部分欄位名稱前後有空白或大小寫不一）。"""
    return re.sub(r'\s+', '', str(key)).lower()


def norm_row(row: dict) -> dict:
    return {norm_key(k): (v.strip() if isinstance(v, str) else v) for k, v in row.items()}


def pick(row: dict, *keys: str):
    """依序取第一個存在的欄位（row 須已 norm_row，keys 也用正規化後的名稱）。"""
    for k in keys:
        if k in row:
            return row[k]
    return None


def find_key(keys, *, all_of=(), any_of=(), none_of=()) -> str | None:
    """在欄位名稱中找出包含 all_of 全部、any_of 任一、且不含 none_of 的欄位；多個符合時取最短。"""
    hits = [k for k in keys
            if all(a in k for a in all_of)
            and (not any_of or any(a in k for a in any_of))
            and not any(n in k for n in none_of)]
    return min(hits, key=len) if hits else None


# 證交所 / 櫃買產業別代碼（公司基本資料的「產業別」為代碼）
INDUSTRIES = {
    '01': '水泥工業', '02': '食品工業', '03': '塑膠工業', '04': '紡織纖維', '05': '電機機械', '06': '電器電纜',
    '08': '玻璃陶瓷', '09': '造紙工業', '10': '鋼鐵工業', '11': '橡膠工業', '12': '汽車工業', '14': '建材營造',
    '15': '航運業', '16': '觀光餐旅', '17': '金融保險業', '18': '貿易百貨', '19': '綜合', '20': '其他',
    '21': '化學工業', '22': '生技醫療業', '23': '油電燃氣業', '24': '半導體業', '25': '電腦及週邊設備業',
    '26': '光電業', '27': '通信網路業', '28': '電子零組件業', '29': '電子通路業', '30': '資訊服務業',
    '31': '其他電子業', '32': '文化創意業', '33': '農業科技業', '34': '電子商務', '35': '綠能環保',
    '36': '數位雲端', '37': '運動休閒', '38': '居家生活', '80': '管理股票', '91': '存託憑證',
}


def industry_name(code: str | None) -> str | None:
    if not code:
        return None
    code = code.strip()
    if code.isdigit():
        code = code.zfill(2)
    return INDUSTRIES.get(code)


# ETF：00 開頭 4–6 碼，可帶英文字尾（0050、00878、00401A）；ETN：02 開頭 6 碼（020000）。
# 權證（03–08 開頭 6 碼、上櫃 7 開頭）等其他代號不建主檔。
ETF_PATTERN = re.compile(r'^(00[0-9]{2,4}[A-Z]?|02[0-9]{4})$')
SYMBOL_PATTERN = re.compile(r'^[0-9A-Z]{4,6}$')
