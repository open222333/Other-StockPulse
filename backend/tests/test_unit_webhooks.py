"""簽章與網址檢查（不需資料庫）。"""
import pytest

from src.webhooks import signing
from src.webhooks.urls import UnsafeURL, check_url


def test_sign_and_verify():
    body = '{"a":1,"中":"文"}'.encode()
    sig = signing.sign('whsec_x', 1700000000, body)
    assert sig.startswith('sha256=') and len(sig) == 7 + 64
    ok = dict(tolerance=300, now=1700000100)
    assert signing.verify('whsec_x', '1700000000', body, sig, **ok) is None
    assert signing.verify('whsec_y', '1700000000', body, sig, **ok) == 'bad_signature'
    assert signing.verify('whsec_x', '1700000000', body + b' ', sig, **ok) == 'bad_signature'
    assert signing.verify('whsec_x', '1700000001', body, sig, **ok) == 'bad_signature'   # 時間戳也被簽進去
    assert signing.verify('whsec_x', '1700000000', body, sig, tolerance=60, now=1700000100) == 'timestamp_out_of_range'
    assert signing.verify('whsec_x', None, body, sig, **ok) == 'missing_signature'
    assert signing.verify('whsec_x', 'abc', body, sig, **ok) == 'bad_timestamp'


def test_secret_format_and_mask():
    s = signing.new_secret()
    assert s.startswith('whsec_') and len(s) > 40 and s != signing.new_secret()
    assert s not in signing.mask(s) and signing.mask(s).startswith('whsec_')


def resolver(*ips):
    async def fake(host, port):
        return list(ips)
    return fake


@pytest.mark.parametrize('url, ips, message', [
    ('http://example.com/hook', ['93.184.215.14'], 'https'),
    ('https://user:pw@example.com/hook', ['93.184.215.14'], '帳號密碼'),
    ('https://localhost/hook', ['127.0.0.1'], '內網'),
    ('https://printer.local/hook', ['192.168.1.5'], '內網'),
    ('https://evil.example.com/hook', ['10.0.0.5'], '內網'),
    ('https://evil.example.com/hook', ['169.254.169.254'], '內網'),           # 雲端 metadata
    ('https://evil.example.com/hook', ['93.184.215.14', '127.0.0.1'], '內網'),  # 任一解析結果是內網就拒絕
    ('https://evil.example.com/hook', ['::1'], '內網'),
    ('https://evil.example.com/hook', ['::ffff:127.0.0.1'], '內網'),
    ('https://127.0.0.1/hook', ['127.0.0.1'], '內網'),
    ('https://example.com:99999/hook', ['93.184.215.14'], '連接埠'),
])
async def test_unsafe_urls_rejected(url, ips, message):
    with pytest.raises(UnsafeURL, match=message):
        await check_url(url, resolve=resolver(*ips))


async def test_public_https_allowed():
    await check_url('https://hooks.example.com/stockpulse?x=1', resolve=resolver('93.184.215.14', '2606:2800::1'))


async def test_private_allowed_only_in_dev(monkeypatch):
    from src import settings
    monkeypatch.setattr(settings, 'WEBHOOK_ALLOW_PRIVATE_URLS', True)
    await check_url('http://localhost:9000/hook', resolve=resolver('127.0.0.1'))


async def test_pinned_transport_connects_to_checked_ip():
    import httpx

    from src.webhooks.transport import PinnedTransport
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200)
    t = PinnedTransport(httpx.MockTransport(handler), resolve=resolver('93.184.215.14'))
    async with httpx.AsyncClient(transport=t) as c:
        await c.post('https://hooks.example.com:8443/x?y=1', content=b'{}')
    r = seen[0]
    assert str(r.url) == 'https://93.184.215.14:8443/x?y=1'          # 連到檢查過的 IP
    assert r.headers['host'] == 'hooks.example.com:8443'             # Host 與 SNI 保留原主機名稱
    assert r.extensions['sni_hostname'] == 'hooks.example.com'


async def test_pinned_transport_ipv6_and_rejects_private():
    import httpx

    from src.webhooks.transport import PinnedTransport
    seen = []
    t = PinnedTransport(httpx.MockTransport(lambda r: seen.append(r) or httpx.Response(200)),
                        resolve=resolver('2606:2800::1'))
    async with httpx.AsyncClient(transport=t) as c:
        await c.post('https://hooks.example.com/x')
    assert str(seen[0].url) == 'https://[2606:2800::1]/x'
    bad = PinnedTransport(httpx.MockTransport(lambda r: httpx.Response(200)), resolve=resolver('10.0.0.1'))
    async with httpx.AsyncClient(transport=bad) as c:
        with pytest.raises(httpx.ConnectError, match='unsafe_url'):
            await c.post('https://hooks.example.com/x')
