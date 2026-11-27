# StockPulse

台股資訊整合網站：彙整證交所、櫃買中心、公開資訊觀測站的公開資料，以及多來源新聞與 AI 摘要。

> 本網站僅提供資訊整合，不構成任何投資建議。

待辦與待決定事項（含與 PersonalFinanceTracker 串接）見 [TODO.md](TODO.md)。

## 專案結構

```
Other-StockPulse/
├── frontend/            # React + Vite + shadcn/ui（由 Template-ReactDashboard 建立）
├── backend/             # FastAPI + PostgreSQL/pgvector（由 Template-PythonVectorAPI 建立）
├── docs/                # 使用說明（webhooks.md）
├── TODO.md              # 待辦事項
├── docker-compose.yml   # web（nginx）+ api + db（+ 選用 ollama）
└── .env.default         # 環境變數範本（複製為 .env）
```

| 區域 | 頁面 | 登入 |
|---|---|---|
| 公開 | 首頁（市場動態）、新聞列表、個股頁、法人籌碼、事件追蹤、AI 摘要 | 不需要 |
| 會員 | 自選股、追蹤通知 | 需登入 |
| 管理後台 | 資料來源管理、爬蟲狀態、AI 摘要設定 | 管理員 |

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

## Webhook

- **追蹤通知**：會員設定自己的 webhook 網址，自選股有新公告、新聞事件、法人異動時推送（HMAC 簽章）
- **外部推送**：管理員建立推送來源，讓自己的爬蟲以簽章推送資料進來

使用方式、簽章驗證範例與 API 見 [docs/webhooks.md](docs/webhooks.md)。

各子專案的詳細說明見 [frontend/README.md](frontend/README.md)、[backend/README.md](backend/README.md)。
