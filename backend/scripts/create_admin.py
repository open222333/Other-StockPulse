"""建立或更新管理員帳號（第一個管理員用這個建立；之後也可用來重設密碼或升級既有帳號）。

python -m scripts.create_admin admin                      # 互動輸入密碼
ADMIN_PASSWORD=... python -m scripts.create_admin admin   # 非互動（CI / 部署）
docker compose exec api python -m scripts.create_admin admin
"""
import argparse
import asyncio
import getpass
import os
import sys

from sqlalchemy import func, select

from src.auth import hash_password
from src.db import SessionLocal, engine
from src.models import User


def _read_password() -> str:
    if pw := os.environ.get('ADMIN_PASSWORD'):
        return pw
    pw = getpass.getpass('密碼（至少 8 字元）：')
    if pw != getpass.getpass('再輸入一次：'):
        sys.exit('兩次密碼不一致')
    return pw


async def main() -> None:
    parser = argparse.ArgumentParser(prog='python -m scripts.create_admin')
    parser.add_argument('username')
    parser.add_argument('--email')
    parser.add_argument('--name', default='')
    args = parser.parse_args()
    password = _read_password()
    if len(password) < 8:
        sys.exit('密碼至少 8 字元')
    try:
        async with SessionLocal() as s:
            user = (await s.execute(
                select(User).where(func.lower(User.username) == args.username.lower()))).scalar_one_or_none()
            if user is None:
                user = User(username=args.username, email=args.email.lower() if args.email else None,
                            name=args.name or args.username, password_hash=hash_password(password), role='admin')
                s.add(user)
                action = '已建立'
            else:
                user.role, user.is_active = 'admin', True
                user.password_hash = hash_password(password)
                user.token_version = (user.token_version or 0) + 1   # 舊的登入全部失效
                action = '已更新（設為管理員並重設密碼）'
            await s.commit()
            print(f'{action}：{user.username}')
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
