# StockPulse 串接說明（給 PFT 等外部程式）

PFT（PersonalFinanceTracker）的後端向 StockPulse 讀取公開的台股資料。兩個系統獨立：只由 PFT 讀取，
**PFT 的持股數量、金額不會送進 StockPulse**。對應 PFT 的同名文件。

## 連線

兩邊都用 Docker Compose 時，StockPulse 建立具名網路 `stockpulse`，PFT 的 API 容器加入後直接連線：

```yaml
# PFT 的 docker-compose.yml
services:
  api:
    networks: [default, stockpulse]
    environment:
      STOCKPULSE_BASE_URL: http://stockpulse-api:8000/api/v1
networks:
  stockpulse:
    external: true        # 先啟動 StockPulse（docker compose up -d）才會有這個網路
```

- 主機名稱用 `stockpulse-api`（網路別名），不用 `api`：PFT 自己的 API 服務也叫 `api`，同一網路內會衝突
- 由 PFT 後端呼叫，不從瀏覽器呼叫，StockPulse 不需要為 PFT 開 CORS
- PFT 收不到 StockPulse 的 outbound webhook（只送 https 公開網址），請由 PFT 定時抓取
- 埠號：StockPulse 為 8080 / 8000 / 5432，PFT 用 8081 / 8001 / 5433

## 通用規則

| 項目 | 規則 |
|---|---|
| 股票識別 | 「市場 + 代號」：`TWSE`（上市）/ `TPEX`（上櫃），例如 `TWSE:2330`、`TPEX:6488`。興櫃不在範圍內 |
| 數值 | 價格、金額、比例一律是**字串**（`"612.0000"`），請用 Decimal 解析，不要轉 float；股數、筆數為整數 |
| 日期 | 台北時間交易日 `YYYY-MM-DD`；時間戳為 ISO 8601（UTC，`Z` 結尾） |
| 列表 | `{items, total, page, page_size}`，參數 `page`（從 1 開始）、`page_size` |
| 錯誤 | `{"detail": "訊息"}`；參數錯誤 422、找不到 404、請求太頻繁 429（含 `Retry-After` 標頭） |
| 個股頁網址 | `/stocks/{symbol}`（例如 `http://localhost:8080/stocks/2330`），不帶市場，轉上市櫃後網址不變 |

## 速率限制與 API key

- 公開端點免登入，每個 IP 每分鐘 120 次（`PUBLIC_RATE_LIMIT_PER_MINUTE`），回應帶 `Cache-Control: public, max-age=60`
- 請求帶 `X-API-Key: <key>` 不受速率限制。給 PFT 請用**唯讀金鑰**：在 StockPulse 的 `.env` 設 `PUBLIC_API_KEYS`（逗號分隔，可多把，例如 `pft:<openssl rand -hex 24>`），整段字串就是金鑰
- 唯讀金鑰只對公開端點有效，不能呼叫管理 / 匯入端點；管理用的 `API_KEY` 也能免速率限制，但權限過大，不要放在 PFT
- 金鑰外洩時，從 `PUBLIC_API_KEYS` 移除並重啟 API 即失效

## 端點

所有路徑前綴 `/api/v1`。

### 批次收盤價（PFT 每天收盤後呼叫一次）

`GET /prices?symbols=TWSE:2330,TPEX:6488&start=2026-12-01&end=2026-12-11`

| 參數 | 說明 |
|---|---|
| `symbols` | 必填，逗號分隔，`市場:代號` 或只給 `代號`，一次最多 100 個 |
| `start`、`end` | 預設最近 7 天；區間最多 400 天 |

```json
{
  "items": [
    {"symbol": "2330", "market": "TWSE", "trade_date": "2026-12-11", "open": "610.0000", "high": "615.0000",
     "low": "605.0000", "close": "612.0000", "change": "7.0000", "volume": 25000000,
     "turnover": "15300000000", "transactions": 45000}
  ],
  "stocks": [{"symbol": "2330", "market": "TWSE", "name": "台灣積體電路製造股份有限公司", "short_name": "台積電",
              "kind": "stock", "industry": "半導體業", "listed_date": "1994-09-05", "is_active": true}],
  "missing": []
}
```

- 以**代號**查詢：股票轉上市櫃後用舊市場查詢仍會回傳；`stocks[].market` 是目前所屬市場，可據以更新 PFT 的資料
- `items[].market` 是該交易日所屬市場
- 當日無成交時 `open` / `high` / `low` / `close` 為 `null`
- `volume` 為成交股數、`turnover` 為成交金額（元）
- 收盤價為原始價格，未還原除權息；需要還原時搭配下方的除權息資料
- 證交所、櫃買 OpenAPI 只提供最新交易日，StockPulse 從開始排程那天起累積歷史

### 股票主檔搜尋

- `GET /stocks?q=台積&market=TWSE&kind=stock&page=1&page_size=20`：`q` 比對代號開頭、名稱、簡稱
- `GET /stocks/{symbol}`：單一股票，找不到回 404

`kind`：`stock`（公司股票）/ `etf`（ETF、ETN）。

### 除權息 / 分割 / 減資行事曆

`GET /corporate-actions?start=2026-12-01&end=2026-12-31&symbol=2330&type=dividend`

| 參數 | 說明 |
|---|---|
| `start`、`end` | 依 `ex_date` 篩選；預設 30 天前到 60 天後 |
| `symbol` | 只看某一檔 |
| `type` | `dividend`（除權息）/ `split`（分割）/ `capital_reduction`（減資） |

| 欄位 | 說明 |
|---|---|
| `ex_date` | 除權息日（分割、減資為恢復買賣日） |
| `cash_dividend` | 每股現金股利（元），尚未公告金額時為 `null` |
| `stock_dividend_ratio` | 配股比例（依來源公告） |
| `ratio` | 分割 / 減資：每 1 股換得的新股數 |
| `payment_date`、`effective_date` | 發放日、生效日（來源有提供時） |

資料來自除權除息預告表：同一事件之後更新金額時會覆蓋，空值不會蓋掉已公告的金額。

### 其他公開端點

| 端點 | 說明 |
|---|---|
| `GET /stocks/{symbol}/prices?start&end` | 單一股票走勢（預設一年，最多 10 年） |
| `GET /institutional?date&symbol&market&sort&order` | 三大法人買賣超（股數） |
| `GET /announcements?symbol&q` | 重大訊息 |
| `GET /news?symbol&q&source` | 新聞（標題、摘要、連結） |
| `GET /market/overview` | 最近交易日漲跌家數、成交金額、漲跌幅與成交量排行 |

完整欄位見 `http://localhost:8000/docs`（OpenAPI）。

## 資料更新時間

排程為台北時間，可在管理後台「爬蟲狀態」調整：

| 資料 | 預設排程 |
|---|---|
| 股票主檔 | 週一至週五 07:20 |
| 收盤價 | 週一至週五 14:40、15:40、17:40 |
| 三大法人 | 週一至週五 16:50、18:50 |
| 除權除息預告 | 週一至週五 18:10 |
| 重大訊息 | 每天 07:00–22:30 每 30 分鐘 |

PFT 建議在 18:00 之後抓當日收盤價。
