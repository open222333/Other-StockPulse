"""簽章規則（outbound 與 inbound 相同）：

    X-StockPulse-Timestamp: <Unix 秒>
    X-StockPulse-Signature: sha256=<hex( HMAC-SHA256(secret, f"{timestamp}.{raw_body}") )>

驗證時要用「收到的原始 body bytes」，不要先 parse 再序列化。時間戳用來防重放。
"""
import hashlib
import hmac
import secrets
import time

SIGNATURE_PREFIX = 'sha256='
HEADER_EVENT = 'X-StockPulse-Event'
HEADER_DELIVERY = 'X-StockPulse-Delivery'
HEADER_TIMESTAMP = 'X-StockPulse-Timestamp'
HEADER_SIGNATURE = 'X-StockPulse-Signature'


def new_secret() -> str:
    return 'whsec_' + secrets.token_urlsafe(32)


def sign(secret: str, timestamp: int | str, body: bytes) -> str:
    mac = hmac.new(secret.encode(), f'{timestamp}.'.encode() + body, hashlib.sha256)
    return SIGNATURE_PREFIX + mac.hexdigest()


def verify(secret: str, timestamp: str | None, body: bytes, signature: str | None, *,
           tolerance: int, now: float | None = None) -> str | None:
    """通過回傳 None，否則回傳原因（不回傳給呼叫端細節以外的資訊）。"""
    if not timestamp or not signature:
        return 'missing_signature'
    try:
        ts = int(timestamp)
    except ValueError:
        return 'bad_timestamp'
    if abs((now or time.time()) - ts) > tolerance:
        return 'timestamp_out_of_range'
    if not hmac.compare_digest(sign(secret, ts, body), signature.strip()):
        return 'bad_signature'
    return None


def mask(secret: str) -> str:
    return secret[:10] + '…' + secret[-4:] if len(secret) > 16 else '…'
