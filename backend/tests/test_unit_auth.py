"""密碼雜湊與 token（不需資料庫）。"""
import jwt

from src import auth


def test_password_hash_roundtrip():
    h = auth.hash_password('correct horse')
    assert h != 'correct horse' and h.startswith('$argon2')
    assert auth.verify_password('correct horse', h)
    assert not auth.verify_password('wrong', h)
    assert not auth.verify_password('anything', None)          # 帳號不存在
    assert not auth.verify_password('anything', 'not-a-hash')


def test_token_roundtrip_and_expiry():
    assert auth.decode_token(auth.create_token('usr_1', 'viewer')) == 'usr_1'
    assert auth.decode_token(auth.create_token('usr_1', 'viewer', expire_minutes=-1)) is None
    assert auth.decode_token('garbage') is None


def test_token_with_other_secret_or_alg_rejected():
    forged = jwt.encode({'sub': 'usr_1', 'role': 'admin', 'exp': 9999999999}, 'other-secret', algorithm='HS256')
    assert auth.decode_token(forged) is None
    unsigned = jwt.encode({'sub': 'usr_1', 'exp': 9999999999}, None, algorithm='none')
    assert auth.decode_token(unsigned) is None
