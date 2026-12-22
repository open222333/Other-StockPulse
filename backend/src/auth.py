"""密碼雜湊（Argon2）與登入 token（JWT, HS256）。"""
import logging
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from src import settings

logger = logging.getLogger(__name__)

ROLES = ('admin', 'operator', 'viewer')
_hasher = PasswordHasher()
_ALGORITHM = 'HS256'
_secret = settings.JWT_SECRET
if not _secret:
    _secret = secrets.token_hex(32)
    logger.warning('未設定 JWT_SECRET，已暫時產生一組；重啟後所有登入都會失效，正式環境請設定')

# 帳號不存在時也做一次驗證，讓回應時間一致，避免從時間差猜出帳號是否存在
_DUMMY_HASH = _hasher.hash(secrets.token_hex(16))


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def create_token(user_id: str, role: str, expire_minutes: int | None = None, version: int = 0) -> str:
    """version = users.token_version；改密碼、重設密碼時遞增，讓之前發出的 token 全部失效。"""
    now = datetime.now(UTC)
    exp = now + timedelta(minutes=expire_minutes or settings.JWT_EXPIRE_MINUTES)
    return jwt.encode({'sub': user_id, 'role': role, 'ver': version, 'iat': now, 'exp': exp}, _secret,
                      algorithm=_ALGORITHM)


def decode_token_claims(token: str) -> tuple[str, int] | None:
    """回傳 (user id, token 版本)；無效或過期回傳 None。舊 token 沒有 ver 視為 0。"""
    try:
        payload = jwt.decode(token, _secret, algorithms=[_ALGORITHM], options={'require': ['sub', 'exp']})
    except jwt.PyJWTError:
        return None
    ver = payload.get('ver', 0)
    return str(payload['sub']), ver if isinstance(ver, int) else -1


def decode_token(token: str) -> str | None:
    """回傳 user id；token 無效或過期回傳 None。角色、版本以資料庫為準（見 api/deps.py）。"""
    claims = decode_token_claims(token)
    return claims[0] if claims else None
