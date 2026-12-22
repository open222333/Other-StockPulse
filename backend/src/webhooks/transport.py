"""送出 webhook 用的 httpx transport：連線前解析並檢查主機，直接連到「檢查過的 IP」（防 DNS rebinding）。

只檢查一次再交給 httpx 自己解析的話，DNS 可能在兩次解析之間改指到內網。這裡把請求的主機換成檢查過的 IP，
並保留原本的 Host 標頭與 TLS SNI（憑證仍以原主機名稱驗證），所以實際連線位址一定是檢查過的那個。
"""
import httpx

from src.webhooks.urls import UnsafeURL, check_url


class PinnedTransport(httpx.AsyncBaseTransport):
    def __init__(self, inner: httpx.AsyncBaseTransport | None = None, resolve=None):
        self.inner = inner or httpx.AsyncHTTPTransport()
        self.resolve = resolve

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url
        try:
            ips = await check_url(str(url), resolve=self.resolve)
        except UnsafeURL as e:
            raise httpx.ConnectError(f'unsafe_url: {e}', request=request) from None
        if not ips:                                     # 開發模式（允許內網）：不改寫
            return await self.inner.handle_async_request(request)
        request.url = url.copy_with(host=ips[0].split('%')[0])     # IPv6 由 httpx 自動加上 []
        request.headers['Host'] = url.netloc.decode('ascii')
        request.extensions = {**request.extensions, 'sni_hostname': url.host}
        return await self.inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self.inner.aclose()


def build_client(user_agent: str) -> httpx.AsyncClient:
    """正式環境送出用的共用 client（lifespan 建立，worker 與測試推送共用）。"""
    return httpx.AsyncClient(transport=PinnedTransport(), headers={'User-Agent': user_agent},
                             follow_redirects=False)
