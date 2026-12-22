# StockPulse

台股資訊整合網站：彙整證交所、櫃買中心、公開資訊觀測站的公開資料，以及多來源新聞與 AI 摘要。

> 本網站僅提供資訊整合，不構成任何投資建議。

待辦與待決定事項（含與 PersonalFinanceTracker 串接）見 [TODO.md](TODO.md)。

## 專案結構

```
Other-StockPulse/
├── frontend/            # React + Vite + shadcn/ui（由 Template-ReactDashboard 建立）
├── backend/             # FastAPI + PostgreSQL/pgvector（由 Template-PythonVectorAPI 建立）
├── docs/                # 使用說明（webhooks.md、stockpulse-integration.md）
├── TODO.md              # 待辦事項
├── docker-compose.yml   # web（nginx）+ api + db（+ 選用 ollama）
└── .env.default         # 環境變數範本（複製為 .env）
```

| 區域 | 頁面 | 登入 |
|---|---|---|
| 公開 | 市場動態（首頁）、股票、個股頁 `/stocks/{代號}`、法人籌碼、除權息、重大訊息、新聞 | 不需要 |
| 會員 | 自選股、追蹤通知（webhook）、設定 | 需登入（`/register` 註冊） |
| 管理後台 | 爬蟲狀態（排程、資料來源、手動執行、執行紀錄）、外部推送來源；AI 摘要設定（待做） | 管理員 |

事件追蹤、AI 摘要尚未實作（見 TODO.md）。

## 資料與內容原則

- 優先使用官方開放資料（證交所、櫃買中心 OpenAPI，公開資訊觀測站公告）；爬蟲遵守各網站使用條款與頻率限制
- 新聞只存標題、摘要、來源連結與發布時間，不轉載全文；AI 摘要標明原始來源
- 定位為「資訊整合」，不提供個股買賣建議，全站附免責聲明

## Docker

```bash
cp .env.default .env                                     # 修改 POSTGRES_PASSWORD
cp backend/conf/config.ini.default backend/conf/config.ini
docker compose up -d --build                             # http://localhost:8080
docker compose --profile ollama up -d                    # 選用：本地 Embedding 模型
```

建立第一個管理員（之後也可用來重設管理員密碼）：

```bash
docker compose exec api python -m scripts.create_admin admin
```

一般會員從網站註冊（`ALLOW_REGISTRATION=false` 可關閉註冊）。

- 前端 nginx 把 `/api` 轉發到 `api` 服務；API 文件：<http://localhost:8000/docs>
- 資料庫資料存在 `./data/postgres`
- 埠號只綁定 `127.0.0.1`；對外開放需自行加 TLS 反向代理

## 本機開發

```bash
# 資料庫
docker compose up -d db

# 後端
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-test.txt
export POSTGRES_HOST=localhost POSTGRES_PASSWORD=change-me
alembic upgrade head
uvicorn src.main:app --reload                            # http://localhost:8000/docs

# 前端（另開終端機）
cd frontend
npm install
npm run dev                                              # /api 由 Vite 轉到 localhost:8000
```

前端在後端 API 完成前可用 mock 資料開發：`frontend/.env.development` 的 `VITE_API_MOCK=true`。

## 資料匯入（爬蟲）

API 啟動時會在行程內執行排程（`SCHEDULER_ENABLED=true`），依管理後台「爬蟲狀態」設定的 cron（台北時間）抓取：

| 工作 | 來源 | 預設排程 |
|---|---|---|
| 股票主檔 | 證交所 `t187ap03_L`、櫃買 `mopsfin_t187ap03_O` | 週一至五 07:20 |
| 每日收盤價 | 證交所 `STOCK_DAY_ALL`、櫃買 `tpex_mainboard_daily_close_quotes` | 週一至五 14:40、15:40、17:40 |
| 除權除息 | 證交所 `TWT48U_ALL`、櫃買 `tpex_exright_prepost` | 週一至五 18:10 |
| 三大法人 | 證交所 `fund/T86`、櫃買 `tpex_3insti_daily_trading` | 週一至五 16:50、18:50 |
| 重大訊息 | 證交所 `t187ap04_L`、櫃買 `mopsfin_t187ap04_O` | 每天 07:00–22:30 每 30 分鐘 |
| 新聞 | 管理後台設定的 RSS / Atom 來源 | 每天 06:00–23:40 每 20 分鐘 |

- 官方 OpenAPI 只提供最新交易日，歷史資料從開始排程那天起累積
- 第一次啟動後，到管理後台依序「立即執行」股票主檔 → 每日收盤價（其他資料需要主檔）
- 每次執行的結果（筆數、失敗原因）記在執行紀錄；官方改網址時可在工作設定的 `urls` 改掉，欄位改版時失敗訊息會列出實際欄位
- 請求間隔、重試、User-Agent、robots.txt 見 `backend/conf/config.ini.default` 的 `[CRAWLER]`
- 分割、減資目前沒有官方 OpenAPI 來源，可用外部推送 `corporate_action.upsert` 匯入

公開端點（免登入、每個 IP 每分鐘 120 次、`Cache-Control` 60 秒）與欄位格式見 [docs/stockpulse-integration.md](docs/stockpulse-integration.md)。

## 與 PFT 串接

PFT 的後端加入 Docker 具名網路 `stockpulse`，以 `http://stockpulse-api:8000/api/v1` 讀取股票主檔、批次收盤價與除權息資料。詳見 [docs/stockpulse-integration.md](docs/stockpulse-integration.md)。

## Webhook

- **追蹤通知**：會員設定自己的 webhook 網址，自選股有新公告、新聞、法人資料、除權息時推送（HMAC 簽章）
- **外部推送**：管理員建立推送來源，讓自己的爬蟲以簽章推送資料進來

使用方式、簽章驗證範例與 API 見 [docs/webhooks.md](docs/webhooks.md)。

各子專案的詳細說明見 [frontend/README.md](frontend/README.md)、[backend/README.md](backend/README.md)。
