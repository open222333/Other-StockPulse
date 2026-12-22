"""推送網址檢查（防 SSRF）：只允許 https 與公開 IP，建立時和每次送出前都檢查。"""
import asyncio
import ipaddress
import socket
from urllib.parse import urlsplit

from src import settings


class UnsafeURL(ValueError):
    pass


async def _resolve(host: str, port: int) -> list[str]:
    infos = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return sorted({info[4][0] for info in infos})


async def check_url(url: str, *, resolve=None) -> list[str]:
    """不安全時拋出 UnsafeURL（訊息可直接顯示給使用者）。resolve 可替換 DNS 查詢（測試用）。
    回傳檢查過的 IP（連線時應使用這些 IP，見 webhooks/transport.py）；允許內網的開發模式回傳空陣列（不檢查）。"""
    resolve = resolve or _resolve
    parts = urlsplit(url)
    allow_private = settings.WEBHOOK_ALLOW_PRIVATE_URLS
    if parts.scheme != 'https' and not (allow_private and parts.scheme == 'http'):
        raise UnsafeURL('網址必須是 https://')
    if not parts.hostname:
        raise UnsafeURL('網址缺少主機名稱')
    if parts.username or parts.password:
        raise UnsafeURL('網址不可包含帳號密碼')
    try:
        port = parts.port or (443 if parts.scheme == 'https' else 80)
    except ValueError:
        raise UnsafeURL('連接埠不正確') from None
    if allow_private:
        return []
    if parts.hostname.lower() in ('localhost',) or parts.hostname.lower().endswith(('.localhost', '.local', '.internal')):
        raise UnsafeURL('不可使用本機或內網網址')
    try:
        addrs = await resolve(parts.hostname, port)
    except OSError:
        raise UnsafeURL('無法解析主機名稱') from None
    if not addrs:
        raise UnsafeURL('無法解析主機名稱')
    for a in addrs:
        ip = ipaddress.ip_address(a.split('%')[0])
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global or ip.is_multicast:
            raise UnsafeURL('不可使用本機或內網網址')
    return list(addrs)
