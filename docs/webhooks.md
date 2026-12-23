# Webhook 使用說明

StockPulse 有兩種 webhook，使用同一套簽章規則：

| 種類 | 方向 | 誰設定 | 用途 |
|---|---|---|---|
| 追蹤通知（outbound） | StockPulse → 你的服務 | 會員 | 自選股有新公告、新聞事件、法人異動時推送 |
| 外部推送（inbound） | 你的服務 → StockPulse | 管理員 | 讓自己的爬蟲或其他服務把資料推進 StockPulse |

所有端點前綴為 `/api/v1`。完整欄位可在 API 文件 <http://localhost:8000/docs> 查看。

## 目錄

- [簽章規則](#簽章規則)
- [追蹤通知（outbound）](#追蹤通知outbound)
  - [建立 webhook](#建立-webhook)
  - [事件](#事件)
  - [推送內容](#推送內容)
  - [接收端驗證簽章](#接收端驗證簽章)
  - [重試與自動停用](#重試與自動停用)
  - [管理 API](#管理-api)
- [外部推送（inbound）](#外部推送inbound)
  - [建立推送來源](#建立推送來源)
  - [送出推送](#送出推送)
  - [回應與重送](#回應與重送)
  - [資料類型](#資料類型)
  - [管理 API](#管理-api-1)
- [設定](#設定)
- [安全性](#安全性)
- [開發：新增事件或資料類型](#開發新增事件或資料類型)

## 簽章規則

每個 webhook / 推送來源有一組 secret（`whsec_` 開頭），**只在建立或重設時顯示一次**，請立即保存。

| 標頭 | 內容 |
|---|---|
| `X-StockPulse-Timestamp` | 送出時間（Unix 秒） |
| `X-StockPulse-Signature` | `sha256=` + `HMAC-SHA256(secret, "{timestamp}.{原始 body}")` 的十六進位 |
| `X-StockPulse-Delivery` | 這次推送的唯一 id，用來去除重複 |
| `X-StockPulse-Event` | 事件名稱（只有 outbound） |

驗證時注意：

1. 用**收到的原始 body bytes** 計算，不要先解析 JSON 再序列化（空白、key 順序、中文跳脫都會改變結果）
2. 用固定時間比較（Python `hmac.compare_digest`、Node `crypto.timingSafeEqual`）
3. 時間戳與現在相差超過 5 分鐘就拒絕，防止有人把舊請求重送

## 追蹤通知（outbound）

### 建立 webhook

需登入（一般會員即可）。每位會員最多 5 個（`WEBHOOK_MAX_PER_USER`）。

```bash
curl -X POST http://localhost:8000/api/v1/me/webhooks \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"url": "https://example.com/stockpulse-hook", "name": "我的通知", "events": ["announcement.created"]}'
```

回應中的 `secret` 只會出現這一次。`events` 留空陣列 = 訂閱全部事件。

網址限制：必須是 `https://`，且不能指向本機或內網（localhost、10.x、192.168.x、169.254.x 等）。

建立後先送一次測試：

```bash
curl -X POST http://localhost:8000/api/v1/me/webhooks/whk_xxx/test -H "Authorization: Bearer $TOKEN"
```

回傳這次送出的結果（`status`、`response_status`、`error`）。測試推送失敗不會計入失敗次數，也不會重試；每個 webhook 每分鐘最多 5 次（`WEBHOOK_TEST_PER_MINUTE`），超過回 429。

網站上的操作介面：登入後的「自選股」與「追蹤通知」頁（`/watchlist`、`/notifications`）。

### 事件

通知只針對**自選股**：會員在個股頁按「加入自選股」（或 `PUT /api/v1/me/watchlist/{symbol}`）後，該股票的新資料才會推送給他。

| 事件 | 觸發時機 |
|---|---|
| `announcement.created` | 自選股有新的重大訊息 / 公告（公開資訊觀測站或外部推送） |
| `news.created` | 自選股有新的新聞（RSS 或外部推送；依標題、摘要辨識相關個股） |
| `institutional.changed` | 自選股當日三大法人買賣超公布 |
| `corporate_action.created` | 自選股有新的除權息 / 分割 / 減資公告 |
| `news_event.created` | 自選股有新的新聞事件（多來源歸併後；事件歸併完成前不會送出） |
| `ping` | 測試推送（不需訂閱） |

`GET /api/v1/me/webhooks/events` 會列出目前所有可訂閱的事件。

規則：

- 只對**新增**的資料通知；重複匯入（例如法人資料同一天抓兩次、已存在的公告）不會重送
- 通知與資料在同一個資料庫交易產生：資料沒寫入就不會推送
- 一則新聞提到多檔自選股時，同一位會員只收到一則，`symbols` 列出他追蹤的那幾檔
- 金額、比例為字串（與公開 API 相同）；法人買賣超為股數整數，正 = 買超
- `stock_url` 是 StockPulse 個股頁的路徑，前面接上網站網址即可

各事件的 `data`：

**`announcement.created`**

```json
{
  "symbol": "2330", "market": "TWSE", "name": "台積電",
  "announcement": {
    "id": "ann_…", "title": "本公司董事會決議股利分派", "url": null,
    "published_at": "2026-12-12T12:18:43+00:00", "source": "twse_mops"
  },
  "stock_url": "/stocks/2330"
}
```

**`news.created`**

```json
{
  "symbols": [{"symbol": "2330", "market": "TWSE", "name": "台積電"}],
  "news": {
    "id": "nws_…", "title": "台積電法說會釋出樂觀展望", "summary": "（摘要）",
    "url": "https://news.example.com/a/1", "published_at": "2026-12-11T08:00:00+00:00", "source": "財經"
  }
}
```

新聞只有標題、摘要與原始連結，不含全文。

**`institutional.changed`**

```json
{
  "symbol": "2330", "market": "TWSE", "name": "台積電", "trade_date": "2026-12-11",
  "foreign_net": 6000100, "trust_net": 300000, "dealer_net": -50000, "total_net": 6250100,
  "unit": "shares", "stock_url": "/stocks/2330"
}
```

**`corporate_action.created`**

```json
{
  "symbol": "2330", "market": "TWSE", "name": "台積電", "action_type": "dividend",
  "ex_date": "2026-12-18", "cash_dividend": "5.00000000", "stock_dividend_ratio": null, "ratio": null,
  "payment_date": null, "effective_date": null, "stock_url": "/stocks/2330"
}
```

`action_type`：`dividend`（除權息）、`split`（分割）、`capital_reduction`（減資）。預告表常先公告日期、之後才補金額，補金額的更新不會再推送一次，最新數字請以公開 API `/corporate-actions` 為準。

**`ping`**：`{"message": "StockPulse webhook 測試", "webhook_id": "whk_…"}`

### 推送內容

```http
POST /stockpulse-hook HTTP/1.1
Content-Type: application/json
User-Agent: StockPulse-Webhook/1.0
X-StockPulse-Event: announcement.created
X-StockPulse-Delivery: dlv_3f9c0a1b2c3d4e5f
X-StockPulse-Timestamp: 1795800000
X-StockPulse-Signature: sha256=5d41402abc4b2a76b9719d911017c592...

{"id":"dlv_3f9c0a1b2c3d4e5f","event":"announcement.created","created_at":"2026-11-27T03:00:00+00:00","data":{...}}
```

`data` 的欄位依事件而定，各事件上線時會補在這裡。重試時 body 與 `X-StockPulse-Delivery` 都相同，時間戳與簽章會重新產生。

### 接收端驗證簽章

**Python（FastAPI）**

```python
import hashlib, hmac, os, time
from fastapi import FastAPI, HTTPException, Request

SECRET = os.environ['STOCKPULSE_WEBHOOK_SECRET']
app = FastAPI()
seen: set[str] = set()   # 正式環境請改用資料庫或 Redis

@app.post('/stockpulse-hook')
async def hook(request: Request):
    body = await request.body()
    ts = request.headers.get('X-StockPulse-Timestamp', '')
    sig = request.headers.get('X-StockPulse-Signature', '')
    if not ts.isdigit() or abs(time.time() - int(ts)) > 300:
        raise HTTPException(401)
    expected = 'sha256=' + hmac.new(SECRET.encode(), f'{ts}.'.encode() + body, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, sig):
        raise HTTPException(401)
    delivery = request.headers['X-StockPulse-Delivery']
    if delivery in seen:          # 重試可能重複送達
        return {'ok': True}
    seen.add(delivery)
    event = await request.json()
    # 耗時的工作放到背景，先回 2xx
    return {'ok': True}
```

**Node.js（Express）**

```js
import crypto from 'node:crypto'
import express from 'express'

const SECRET = process.env.STOCKPULSE_WEBHOOK_SECRET
const app = express()

// 必須拿原始 body，不能用 express.json()
app.post('/stockpulse-hook', express.raw({ type: 'application/json' }), (req, res) => {
  const ts = req.get('X-StockPulse-Timestamp') ?? ''
  const sig = req.get('X-StockPulse-Signature') ?? ''
  if (!/^\d+$/.test(ts) || Math.abs(Date.now() / 1000 - Number(ts)) > 300) return res.sendStatus(401)
  const expected = 'sha256=' + crypto.createHmac('sha256', SECRET).update(`${ts}.`).update(req.body).digest('hex')
  const a = Buffer.from(expected), b = Buffer.from(sig)
  if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) return res.sendStatus(401)
  const event = JSON.parse(req.body.toString('utf8'))
  res.sendStatus(204)
})
```

接收端建議：

- 10 秒內回 2xx，耗時處理放背景（逾時算失敗）
- 以 `X-StockPulse-Delivery` 去重；同一則通知可能因重試送達不只一次
- 不要跟隨轉址：StockPulse 不會跟隨 3xx，3xx 算失敗
- 不想再收到時回 `410 Gone`，該 webhook 會立即停用

### 重試與自動停用

- 2xx 算成功；其他狀態碼、逾時、連線失敗算失敗
- 失敗後依序在 1 分鐘、5 分鐘、30 分鐘、2 小時、6 小時後重試，共最多 6 次，之後標記 `failed`
- 連續失敗 20 次（`WEBHOOK_DISABLE_AFTER_FAILURES`）自動停用，原因寫在 `disabled_reason`
- 修好接收端後用 `PATCH ... {"is_active": true}` 重新啟用，失敗計數歸零
- 送出紀錄：`GET /api/v1/me/webhooks/{id}/deliveries`（狀態、次數、HTTP 狀態碼、耗時）

### 管理 API

列表回應格式為 `{items, total, page, page_size}`。都需登入，只能操作自己的 webhook（別人的回 404）。

| 方法 | 路徑 | 說明 |
|---|---|---|
| `GET` | `/me/webhooks/events` | 可訂閱的事件 |
| `GET` | `/me/webhooks` | 列出（secret 只顯示遮蔽後的 `secret_hint`） |
| `POST` | `/me/webhooks` | 建立：`url`、`name`、`events`；回傳 `secret` |
| `PATCH` | `/me/webhooks/{id}` | 修改 `url`、`name`、`events`、`is_active` |
| `DELETE` | `/me/webhooks/{id}` | 刪除（連同送出紀錄） |
| `POST` | `/me/webhooks/{id}/rotate-secret` | 重設 secret，舊的立即失效 |
| `POST` | `/me/webhooks/{id}/test` | 立即送一次 `ping` |
| `GET` | `/me/webhooks/{id}/deliveries` | 送出紀錄，新的在前（分頁：`page`、`page_size` 最多 200） |

## 外部推送（inbound）

### 建立推送來源

需管理員。

```bash
curl -X POST http://localhost:8000/api/v1/admin/inbound-sources \
  -H "Authorization: Bearer $ADMIN_TOKEN" -H 'Content-Type: application/json' \
  -d '{"name": "my-crawler", "allowed_types": ["document.upsert"]}'
```

回應：

```json
{
  "id": "src_1a2b3c4d5e6f7a8b",
  "name": "my-crawler",
  "endpoint": "/api/v1/webhooks/inbound/src_1a2b3c4d5e6f7a8b",
  "allowed_types": ["document.upsert"],
  "secret": "whsec_...（只顯示這一次）"
}
```

`allowed_types` 限制這個來源能推送的類型；空陣列 = 全部。建議每個外部服務各建一個來源，外洩時只需重設那一個。

### 送出推送

推送端不需要登入，以簽章驗證身分。body 格式：

```json
{"type": "document.upsert", "data": { ... }}
```

**Python**：直接使用 `backend/scripts/send_inbound.py` 的 `push()`，或用命令列：

```bash
export STOCKPULSE_INBOUND_SECRET=whsec_...
python -m scripts.send_inbound \
  --url http://localhost:8080/api/v1/webhooks/inbound/src_1a2b3c4d5e6f7a8b \
  --type document.upsert --delivery-id my-crawler-news-001 \
  --data '{"external_id": "news-001", "title": "台積電法說會重點", "content": "（摘要內容）"}'
```

**curl**：

```bash
BODY='{"type":"document.upsert","data":{"external_id":"news-001","title":"標題","content":"內容"}}'
TS=$(date +%s)
SIG="sha256=$(printf '%s.%s' "$TS" "$BODY" | openssl dgst -sha256 -hmac "$STOCKPULSE_INBOUND_SECRET" -hex | sed 's/^.* //')"
curl -X POST "http://localhost:8080/api/v1/webhooks/inbound/src_1a2b3c4d5e6f7a8b" \
  -H 'Content-Type: application/json' \
  -H "X-StockPulse-Delivery: news-001" -H "X-StockPulse-Timestamp: $TS" -H "X-StockPulse-Signature: $SIG" \
  --data-raw "$BODY"
```

`X-StockPulse-Delivery` 請用**每筆資料固定**的值（例如「來源-文章編號」），失敗重送時沿用同一個。

### 回應與重送

| 狀態碼 | 意義 | 推送端該做什麼 |
|---|---|---|
| `200` | 處理完成；`duplicate: true` 表示這個 delivery 之前已處理過 | 完成 |
| `400` | 缺 `X-StockPulse-Delivery` 或 body 不是 JSON | 修正後再送 |
| `401` | 簽章錯誤、時間戳超過 5 分鐘、來源不存在或已停用（不區分原因） | 檢查 secret、時鐘、網址 |
| `403` | 這個來源不允許此類型 | 調整 `allowed_types` |
| `409` | 同一個 delivery 正在處理中 | 稍後重送 |
| `413` | body 超過 1 MB（`INBOUND_MAX_BODY_BYTES`） | 拆成多筆 |
| `422` | 類型不支援或資料欄位有誤（`detail` / `error` 說明原因） | 修正資料，不要原樣重送 |
| `503` | 暫時失敗（例如 Embedding 服務無回應） | 用**同一個** delivery id 稍後重送 |

成功回應：

```json
{"id": "ibe_...", "status": "processed", "duplicate": false, "result": {"document_id": "doc_...", "replaced": false}}
```

### 資料類型

`GET /api/v1/admin/inbound-sources/types` 列出目前支援的類型。

**`document.upsert`**：新增或更新一份文件（切塊、產生向量，可供搜尋）

| 欄位 | 必填 | 說明 |
|---|---|---|
| `external_id` | ✅ | 來源端唯一編號；同一來源同編號會覆蓋舊的 |
| `content` | ✅ | 內容（新聞請只放摘要，不要放全文） |
| `title` | | 標題 |
| `metadata` | | 其他欄位（例如 `{"url": "...", "published_at": "..."}`） |

文件的 `source` 會記為 `inbound:<來源名稱>`。

**`news.upsert`**：新增一則新聞（同網址只存一次，已存在時回 `created: false`）

| 欄位 | 必填 | 說明 |
|---|---|---|
| `url` | ✅ | 原文網址 |
| `title` | ✅ | 標題 |
| `published_at` | ✅ | 發布時間（ISO 8601；沒有時區時視為 UTC） |
| `summary` | | 摘要（最多 1000 字；不要送全文） |
| `symbols` | | 相關股票代號；不給時依標題與摘要裡的代號、簡稱辨識 |

**`announcement.upsert`**：新增一則公告（同一來源同 `external_id` 只存一次）

| 欄位 | 必填 | 說明 |
|---|---|---|
| `external_id` | ✅ | 來源端唯一編號 |
| `title` | ✅ | 主旨 |
| `published_at` | ✅ | 發布時間 |
| `symbol`、`company_name`、`content`、`url` | | 股票代號、公司名稱、說明、原文網址 |

**`corporate_action.upsert`**：新增或更新一筆除權息 / 分割 / 減資（股票須已在主檔；同代號 + 類型 + 日期會更新，空值不覆蓋已有值）

| 欄位 | 必填 | 說明 |
|---|---|---|
| `symbol` | ✅ | 股票代號 |
| `action_type` | ✅ | `dividend` / `split` / `capital_reduction` |
| `ex_date` | ✅ | 除權息日（分割、減資填恢復買賣日） |
| `cash_dividend` | | 每股現金股利（字串，例如 `"5.0"`） |
| `stock_dividend_ratio` | | 配股比例 |
| `ratio` | 分割 / 減資必填 | 每 1 股換得的新股數（分割 > 1、減資 < 1） |
| `payment_date`、`effective_date`、`note` | | 發放日、生效日、備註 |

這三種的 `source` 記為 `inbound:<來源名稱>`，透過公開端點（`/news`、`/announcements`、`/corporate-actions`）查詢。

### 管理 API

都需管理員。

| 方法 | 路徑 | 說明 |
|---|---|---|
| `GET` | `/admin/inbound-sources/types` | 支援的資料類型 |
| `GET` | `/admin/inbound-sources` | 列出來源（分頁） |
| `POST` | `/admin/inbound-sources` | 建立：`name`、`allowed_types`；回傳 `secret` |
| `PATCH` | `/admin/inbound-sources/{id}` | 修改 `allowed_types`、`is_active` |
| `DELETE` | `/admin/inbound-sources/{id}` | 刪除（連同收件紀錄） |
| `POST` | `/admin/inbound-sources/{id}/rotate-secret` | 重設 secret，舊的立即失效 |
| `GET` | `/admin/inbound-sources/{id}/events` | 收到的推送與處理結果，新的在前（分頁） |

## 設定

環境變數或 `backend/conf/config.ini` 的 `[WEBHOOK]`：

| 變數 | 說明 | 預設 |
|---|---|---|
| `WEBHOOK_WORKER_ENABLED` | API 行程內執行送出 worker | `true` |
| `WEBHOOK_POLL_SECONDS` | 沒有待送項目時多久檢查一次 | `5` |
| `WEBHOOK_TIMEOUT` | 每次送出逾時（秒） | `10` |
| `WEBHOOK_MAX_PER_USER` | 每位會員最多幾個 webhook | `5` |
| `WEBHOOK_DISABLE_AFTER_FAILURES` | 連續失敗幾次自動停用 | `20` |
| `WEBHOOK_ALLOW_PRIVATE_URLS` | **僅限本機開發**：允許 http 與本機 / 內網網址 | `false` |
| `INBOUND_MAX_BODY_BYTES` | 外部推送 body 上限 | `1000000` |
| `INBOUND_TOLERANCE_SECONDS` | 簽章時間戳容許誤差（秒） | `300` |
| `WEBHOOK_TEST_PER_MINUTE` | 每個 webhook 每分鐘測試推送上限 | `5` |
| `WEBHOOK_DELIVERY_RETENTION_DAYS` | 送出紀錄（成功 / 失敗）保留天數；`0` = 不刪 | `30` |
| `INBOUND_EVENT_RETENTION_DAYS` | 外部推送收件紀錄保留天數；`0` = 不刪 | `30` |

多台 API 同時開 worker 也不會重複送出（以資料庫列鎖 `FOR UPDATE SKIP LOCKED` 分配）。worker 每小時清除一次過期紀錄；待重試的推送不會被清除。

本機測試追蹤通知：設 `WEBHOOK_ALLOW_PRIVATE_URLS=true`，在本機起一個接收端（例如上面的 FastAPI 範例跑在 `http://localhost:9000`）。

## 安全性

- **SSRF**：建立時與每次送出前都會解析網址，任何一個 IP 是本機、內網、link-local（含雲端 metadata `169.254.169.254`）就拒絕；不跟隨轉址。送出時直接連到**檢查過的那個 IP**（Host 標頭與 TLS 憑證驗證仍用原主機名稱，見 `backend/src/webhooks/transport.py`），DNS 在檢查後被改指（DNS rebinding）也連不到內網。送出 client 不使用環境變數的 HTTP proxy
- **secret 儲存**：HMAC 需要原始 secret，所以以明文存在資料庫（`webhooks.secret`、`inbound_sources.secret`）；API 只在建立 / 重設時回傳，列表只顯示遮蔽後的 `secret_hint`。資料庫備份請一併保護
- **外洩處理**：用 `rotate-secret` 重設，舊 secret 立即失效
- **inbound 回應**：來源不存在、停用、簽章錯誤都回同一個 `401`，不透露來源是否存在
- **新聞版權**：外部推送新聞時只送標題、摘要、來源連結與發布時間，不要推全文

## 開發：新增事件或資料類型

**新增 outbound 事件**：在 `backend/src/webhooks/outbound.py` 的 `EVENTS` 加一行，於資料產生處呼叫：

```python
from src.webhooks.outbound import dispatch

await dispatch(session, 'announcement.created', {'stock_id': '2330', ...}, user_ids=追蹤者的 user id)
await session.commit()   # 與資料同一個交易，資料寫入失敗就不會推送
```

`user_ids=None` 代表所有會員。並在本文件的[事件](#事件)補上 `data` 欄位說明。

**新增 inbound 類型**：在 `backend/src/webhooks/inbound.py` 註冊 handler：

```python
@handler('news.items', '一批新聞（標題、摘要、來源連結、發布時間）')
async def news_items(session, provider, source, data: dict) -> dict:
    ...                     # 資料有誤 raise ValueError（回 422）；暫時性錯誤直接拋出（回 503，可重送）
    return {'inserted': n}
```

並在本文件的[資料類型](#資料類型)補上欄位說明。
