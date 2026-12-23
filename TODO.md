# 待辦事項

架構與啟動方式見 `README.md`；Webhook 見 `docs/webhooks.md`。

## 已完成

- [x] 專案結構：`frontend/`（Template-ReactDashboard）+ `backend/`（Template-PythonVectorAPI），根目錄 docker-compose
- [x] 後端會員帳號與登入：JWT、角色 admin / operator / viewer、註冊、`create_admin`
- [x] 登入頁不顯示、不預填 mock 帳密
- [x] Webhook：會員追蹤通知（outbound）、外部推送（inbound）、`docs/webhooks.md`
- [x] **市場範圍**（已定案）：上市（`TWSE`）+ 上櫃（`TPEX`），興櫃暫不納入；`market` 欄位保留擴充空間
- [x] **個股頁網址**（已定案，不可再改）：`/stocks/{symbol}`（例如 `/stocks/2330`）。台股代號跨上市櫃不重複，轉市時代號不變，網址不帶市場；市場顯示在頁面上

## 待決定

- [ ] **Embedding 模型**：第一次 migration 新聞向量前決定；預設 `nomic-embed-text`（768 維，偏英文），中文新聞建議 `bge-m3`（1024 維）

## 資料來源與匯入

- [x] 排程 / 背景任務（APScheduler），每個來源記錄執行結果給後台「爬蟲狀態」（`backend/src/market/`）
- [x] **股票主檔**：代號、名稱、簡稱、市場、產業、上市日（證交所、櫃買 OpenAPI）
- [x] **每日收盤價**：開高低收、成交量（證交所、櫃買 OpenAPI）；保留歷史（官方只給最新交易日，從開始排程起累積）
- [x] **除權息**：除權除息預告表（證交所 `TWT48U_ALL`、櫃買 `tpex_exright_prepost`）：除權息日、現金股利、配股比例
- [ ] **分割 / 減資、發放日**：資料表已支援，目前只能用外部推送 `corporate_action.upsert` 匯入；需找官方來源（公開資訊觀測站）
- [x] 三大法人買賣超（證交所 T86、櫃買 OpenAPI）
- [x] 公開資訊觀測站重大訊息 / 公告（經證交所 `t187ap04_L`、櫃買 `mopsfin_t187ap04_O`）
- [x] 新聞：只存標題、摘要、來源連結、發布時間，不存全文（RSS / Atom，來源在管理後台設定；依標題辨識相關個股）
- [x] 爬蟲遵守使用條款與 robots.txt：請求間隔、重試退避、User-Agent；頻率可在後台調整
- [x] 外部推送（inbound）新增專用類型：`news.upsert`、`announcement.upsert`、`corporate_action.upsert`

## 後端 API

統一規則（與 PFT 一致，見下方「與 PFT 串接」）：

- 股票識別一律用「市場 + 代號」：`TWSE` / `2330`、`TPEX` / `6488`
- 價格、金額、比例以**字串**傳遞（`"612.0000"`），資料庫用 `NUMERIC`，不用 float
- 日期為台北時間交易日 `YYYY-MM-DD`；時間戳以 UTC 儲存
- 列表 `{items, total, page, page_size}`，錯誤 `{detail}`

項目：

- [x] 資料表：股票主檔、每日行情、除權息 / 公司行動、法人買賣超、公告、新聞、爬蟲排程與執行紀錄（migration `0004`）
- [x] 資料表：自選股（migration `0005`）；通知以 webhook 推送（送出紀錄在 `webhook_deliveries`），站內通知中心暫不做
- [ ] 資料表：事件、AI 摘要
- [x] 公開端點（免登入、唯讀、每 IP 速率限制、Cache-Control）：
  - [x] 股票主檔搜尋：代號、名稱、市場（`/stocks`、`/stocks/{symbol}`）
  - [x] 批次收盤價：多個代號 × 日期區間（`/prices`，PFT 每天收盤後打一次）
  - [x] 除權息 / 分割 / 減資行事曆：依日期區間、依代號（`/corporate-actions`）
  - [x] 市場動態、新聞、法人籌碼、重大訊息、個股走勢（`/market/overview`、`/news`、`/institutional`、`/announcements`、`/stocks/{symbol}/prices`）
  - [ ] 事件、AI 摘要
- [x] 需 admin：資料來源、爬蟲（`/admin/crawlers`）
- [x] 需登入：自選股（`/me/watchlist`）、追蹤通知（`/me/webhooks`）
- [ ] 需 admin：AI 設定
- [ ] Hybrid Search：代號 / 名稱精確比對 + 語意搜尋（前端頂欄搜尋、⌘K）
- [ ] 新聞向量化：跨來源事件歸併與去重
- [x] （選用）唯讀 API key：`PUBLIC_API_KEYS`（逗號分隔），只免除公開端點速率限制，不能呼叫管理 / 匯入端點；見 `docs/stockpulse-integration.md`
- [ ] （選用）個人 API token：權限只到「自選股」，可撤銷；給 PFT 同步持股代號用（不收股數、金額）

## 前端

- [x] 路由分三區：公開（allowGuest）、需登入（`<RequireAuth />`）、管理員（新增 `<RequireRole roles={['admin']} />`）；`nav.ts` 重排
- [x] 註冊頁
- [x] 公開頁：首頁（市場動態）、股票列表、個股頁、法人籌碼、除權息行事曆、重大訊息、新聞列表；移除模板範例頁 projects / analytics / charts / dashboard
- [ ] 公開頁：事件追蹤、AI 摘要
- [x] 個股頁：收盤價走勢、除權息紀錄、三大法人、相關公告與新聞
- [x] 會員：自選股頁（排序、移除）、個股頁「加入自選股」、追蹤通知設定（webhook：secret 只顯示一次、測試推送、送出紀錄、重新啟用）
- [x] 管理後台：資料來源（排程、RSS、官方網址）、外部推送來源、爬蟲狀態 / 執行紀錄 / 收件紀錄
- [ ] 管理後台：AI 摘要設定
- [x] 前端改接真實後端（`VITE_API_MOCK=false`），mock 補上新端點

## 會員通知

- [x] 公告、新聞、三大法人、公司行動寫入時對追蹤者推送（`backend/src/notify.py`，由 importers 呼叫；只對新增資料，重複匯入不重送）
- [x] `docs/webhooks.md` 補上各事件的 `data` 欄位（新增事件 `news.created`、`corporate_action.created`）
- [ ] 新聞事件歸併完成後，觸發 `news_event.created`

## 合規

- [x] 程式與文件不含投資建議用語；`scripts/check-compliance.sh` 檢查（CI 每次執行）
- [ ] AI 摘要提示詞禁止產出買賣建議（AI 摘要完成時）
- [x] 頁尾免責聲明與資料來源
- [ ] AI 摘要區免責聲明、標明原始來源（AI 摘要完成後）
- [x] 不接收任何使用者的持股數量或金額（自選股只記代號與順序；與 PFT 串接時亦同）

## 與 PFT 串接

PFT（`Other-PersonalFinanceTracker`）：個人自架的財務管理系統，私密、單一使用者。對應 PFT `TODO.md`「與 StockPulse 串接」。

原則：**兩個系統獨立，只由 PFT 後端向 StockPulse 讀取公開資料**；PFT 的持股、金額不送進 StockPulse。

StockPulse 這邊要做的（上方各節已列入，這裡彙整）：

- [x] 股票主檔與每日收盤價匯入
- [x] 公開端點：股票主檔搜尋、批次收盤價、除權息 / 分割 / 減資行事曆
- [x] 個股頁網址定案：`/stocks/{symbol}`（PFT 持股頁會連過來）
- [x] `docs/stockpulse-integration.md`：端點、欄位、錯誤格式、速率限制（與 PFT 的同名文件對應）
- [x] docker-compose 加具名網路 `stockpulse`；PFT 以 `http://stockpulse-api:8000` 連線（網路別名，避免與 PFT 自己的 `api` 服務同名衝突；PFT 的 TODO 需同步）
- [x] （選用）唯讀 API key（`PUBLIC_API_KEYS`）
- [ ] （選用）只限自選股的個人 API token

注意：

- PFT 由後端呼叫 StockPulse，不從瀏覽器呼叫，StockPulse 不需為 PFT 開 CORS
- PFT 收不到 StockPulse 的 outbound webhook（只接受 https、不可指向本機 / 內網），由 PFT 定時抓取；不為此放寬 SSRF 限制
- 埠號：StockPulse 維持 8080 / 8000 / 5432，PFT 改用 8081 / 8001 / 5433

## 驗證

- [x] 未登入可瀏覽所有公開頁；未登入進需登入頁（自選股、追蹤通知、設定）導向登入（前端測試）
- [x] 一般會員進不了 `/admin`（前後端都擋，有測試）
- [x] 公開端點的金額欄位全為字串、日期格式正確（PFT 依賴；Decimal 一律輸出定點字串）
- [ ] 事件歸併與搜尋結果抽查
- [x] 前端 typecheck / lint / test / build、後端單元與整合測試通過（2026-12-23）；GitHub Actions 每次 push / PR 執行
- [ ] 第一次接上真實官方 API 後核對：櫃買部分端點（三大法人、除權息、重大訊息）的欄位名稱無法事先驗證，解析器以關鍵字比對；若失敗，爬蟲狀態會列出實際欄位

## 優化待辦（自動檢查）

最後檢查：2026-12-15 20:11（Asia/Tokyo），對應 commit：86e04e5

> 首次檢查：涵蓋整個專案（已 commit 的程式碼）。已列在上方各節的事項（公開端點速率限制與快取、註冊頁、移除模板範例頁等）不重複列出。

### 優化

- [x] **登入／註冊無暴力破解防護**（已加 `backend/src/api/throttle.py`：同 IP + 帳號 / 同 IP / 同帳號的失敗上限，註冊每 IP 每小時上限，改密碼同樣限制；設定見 `[AUTH]`）：`backend/src/api/auth.py:28-63` 的 login / register 沒有速率限制或失敗鎖定（上方「後端 API」的速率限制只涵蓋公開端點）。建議：依 IP + 帳號限制嘗試次數、連續失敗延遲；取得真實 IP 需在 `backend/docker/Dockerfile` 的 uvicorn 加 `--proxy-headers --forwarded-allow-ips`（nginx 已送 X-Forwarded-For）。優先度：高｜加入：2026-12-13
- [x] **nginx 無安全標頭**（已加 `frontend/docker/security-headers.conf`：CSP、nosniff、X-Frame-Options、Referrer-Policy、Permissions-Policy；以 headless Chromium 確認各頁無 CSP 違規）
- [ ] **前端 token 存 localStorage**：`frontend/src/features/auth/store.ts:1-29`。CSP 已降低 XSS 風險；長期改 httpOnly cookie（store.ts 註解已提，需後端改發 cookie 並加 CSRF 防護）。優先度：中｜加入：2026-12-13
- [x] **/health 公開且洩漏內部資訊**（已改：訪客只回 `status`，詳細 checks 與 `deep` 限管理員或 `API_KEY`）：`backend/src/api/health.py:15-52`（`main.py:57` 未加權限）回傳 extension 版本、索引名稱、Embedding 模型；`deep=true` 任何人都能觸發對 Embedding 服務的請求。建議：公開版只回 `status`，詳細 checks 與 deep 限 admin 或 X-API-Key。優先度：中｜加入：2026-12-13
- [x] **Webhook 送出有 DNS rebinding 空窗**（已加 `backend/src/webhooks/transport.py`：連到檢查過的 IP，保留 Host / SNI）：`backend/src/webhooks/urls.py:19-49` 先解析檢查，`outbound.py:90-93` 由 httpx 再解析一次連線。建議：以檢查過的 IP 連線（自訂 transport，保留 Host / SNI），或在 transport 層檢查實際連線位址。優先度：中｜加入：2026-12-13
- [x] **改密碼後舊 JWT 仍有效（最長 7 天）**（已加 `users.token_version`，migration `0006`；改密碼回傳新 token，其他裝置登出；`create_admin` 重設密碼也會讓舊 token 失效）：`backend/src/api/auth.py:71-78`、`backend/src/auth.py:43-49`。建議：users 加 `token_version`（或 `password_changed_at`），token 帶版本，`api/deps.py:_load_user` 比對；也可用於強制登出。優先度：中｜加入：2026-12-13
- [x] **測試推送無頻率限制、每次新建 httpx client**（已改：每個 webhook 每分鐘 `WEBHOOK_TEST_PER_MINUTE` 次；lifespan 建立共用 client，worker 共用）：`backend/src/api/webhooks.py:49-52, 118-143`。建議：每個 webhook 限制每分鐘次數；改用 lifespan 建立、放在 `app.state` 的共用 client（worker 也共用）。優先度：中｜加入：2026-12-13
- [x] **送出 / 收件紀錄無保存期限**（已加 `WEBHOOK_DELIVERY_RETENTION_DAYS`、`INBOUND_EVENT_RETENTION_DAYS`，預設 30 天，worker 每小時清除）：`webhook_deliveries`、`inbound_events`（`backend/src/models.py:93-136`）會持續增長。建議：worker 定期刪除 N 天前的 success / failed 紀錄（新增設定如 `WEBHOOK_DELIVERY_RETENTION_DAYS`）。優先度：中｜加入：2026-12-13
- [x] **（已改用 `@>`）inbound `document.upsert` 刪除舊文件用不到索引**：`backend/src/webhooks/inbound.py:42-43` 以 `metadata->>'external_id'` 等值比對，GIN 索引 `ix_documents_metadata` 無法使用。建議：改 `Document.metadata_.contains({'external_id': ...})`（`@>`），或加 `(source, (metadata->>'external_id'))` 運算式索引。優先度：低｜加入：2026-12-13
- [x] **（已改相關子查詢，只算當頁）文件列表 chunk 數子查詢掃全部 chunks**：`backend/src/api/documents.py:43-48` 對整張 chunks GROUP BY。建議：先取當頁文件 id 再計數（或 correlated subquery）。模板端點，若之後移除可略。優先度：低｜加入：2026-12-13
- [x] **（已加 `backend/requirements.lock`，Docker 與 CI 依鎖定檔安裝）後端依賴未固定版本**：`backend/requirements.txt` 全為 `>=`（檔頭自述「建議固定版本」）。建議：用 pip-tools / uv 產生鎖定檔，Docker build 依鎖定檔安裝。優先度：低｜加入：2026-12-13
- [x] **（已加 `.github/workflows/ci.yml`：前端、後端含 pgvector、合規檢查）沒有 CI**：`.github/` 底下沒有 workflow。建議：GitHub Actions 跑 CLAUDE.md 規定的 `npm run typecheck` / `lint` / `test` 與 `pytest`（含 pgvector service container）。優先度：低｜加入：2026-12-13
- [x] **（已統一中文）錯誤訊息語言不一致**：`'Webhook not found'`（`backend/src/api/webhooks.py:45`）、`'Source not found'`（`api/inbound.py:124`）、`'Document not found'`（`api/documents.py:58`）為英文，前端會直接顯示 `detail`；CLAUDE.md 規定介面文字用繁中。建議：統一中文訊息。優先度：低｜加入：2026-12-13
- [x] **UI：角色顯示英文代碼**（已改用 `config/nav.ts` 的 `ROLE_LABELS`）：`frontend/src/components/layout/topbar.tsx:118`、`frontend/src/pages/settings.tsx:36` 直接顯示 admin / viewer。建議：共用 `ROLE_LABELS`（管理員／維運／會員）。優先度：低｜加入：2026-12-13
- [x] **UI：登入欄位標籤不完整**（已改「帳號或 Email」）：`frontend/src/pages/login.tsx:18, 66` 標示「帳號」，後端接受帳號或 Email。建議：改為「帳號或 Email」。優先度：低｜加入：2026-12-13

### 重複功能

- [x] **（已抽 `api/common.py` 的 `get_or_404`）「依 id 取得否則 404」重複**：`backend/src/api/webhooks.py:42-46`（`_own`）、`api/inbound.py:121-125`（`_get`）、`api/documents.py:54-58`。建議：共用 `get_or_404(session, Model, id, label)`，訊息一併中文化。優先度：低｜加入：2026-12-13
- [x] **（已抽 `reveal_secret`、`rotate_secret`）「產生 secret、只回傳一次」流程重複**：`backend/src/api/webhooks.py:67-79, 108-115` 與 `api/inbound.py:139-149, 169-174`（建立與 rotate 各一份）。建議：抽共用 helper（產生 / 輪替 secret + `*Created` 回應）。優先度：低｜加入：2026-12-13
- [x] **（已抽 `validate_choices`）白名單驗證重複**：`backend/src/api/webhooks.py:28-32`（`_check_events`）與 `api/inbound.py:114-118`（`_check_types`）邏輯相同。建議：共用 `validate_choices(values, allowed, label)`。優先度：低｜加入：2026-12-13
- [x] **（已抽 `components/theme-options.ts`）主題選項寫了三次**：`frontend/src/components/layout/topbar.tsx:87-97`、`components/layout/command-menu.tsx:38-48`、`pages/settings.tsx:50-54`。建議：`theme-provider.tsx` 匯出 `THEME_OPTIONS`（value、label、icon）共用。優先度：低｜加入：2026-12-13

### 模板化／規範化

- [x] **（已改：documents、送出紀錄、推送來源、收件紀錄、使用者皆為 `Page[T]`；`paginate` 移到 `api/common.py`）列表回應格式不一致**（新資料端點已用泛型 `Page[T]` 與 `api/market.py` 的 `paginate`；舊的 documents / deliveries / inbound 尚未改）：規範為 `{items, total, page, page_size}`（上方「後端 API」統一規則），但 `DocumentList` 只有 items / total 且用 limit / offset（`backend/src/schemas.py:32-34`、`api/documents.py:37-49`），deliveries、inbound sources / events 直接回陣列（`api/webhooks.py:146`、`api/inbound.py:133, 177`）。建議：建立泛型 `Page[T]` schema 與 `paginate(session, stmt, page, page_size)` 共用模組，新資料端點一律使用（前端 `toPaginated` 已支援）。優先度：中｜加入：2026-12-13
- [x] **前端缺台股專用格式化工具**（已加 `formatPrice`、`formatChange`、`formatPercent`、`formatLots`、`formatAmount`、`formatTradeDate`、`changeTone`；`formatDateTime` 固定台北時區）：價格 / 金額以字串傳遞（`"612.0000"`），`frontend/src/lib/format.ts` 只有 `formatNumber(number)`，且 `formatDateTime` 用瀏覽器時區。建議：新增 `formatPrice`、`formatChange`（漲跌色）、`formatPercent`、`formatVolume`、`formatTradeDate`（固定 `Asia/Taipei`），各頁面不自行 `parseFloat`。優先度：中｜加入：2026-12-13
- [x] **query key 寫法不一**（範例頁已移除；新功能用 `marketKeys`、`adminKeys`）：`frontend/src/features/dashboard/api.ts:23, 27` 用字面陣列，projects / analytics 用 `xxxKeys` factory。建議：新功能一律用 keys factory（移除模板頁時一併清理）。優先度：低｜加入：2026-12-13
- [x] **（已統一 `status` 常數）HTTP 狀態碼寫法不一**：`backend/src/api/inbound.py`（422 / 404 / 409 / 201）、`api/webhooks.py`（409 / 422）、`api/documents.py:33` 用數字，其他用 `status.HTTP_*`。建議：統一用 `status` 常數。優先度：低｜加入：2026-12-13

### 推薦實作功能

- [x] **（已加；成功後以回傳的 session 取代 token）設定頁加「變更密碼」**：後端已有 `POST /auth/change-password`（成功時回傳新 token，前端需以回傳的 session 取代目前 token）（`backend/src/api/auth.py:71`），`frontend/src/pages/settings.tsx` 沒有對應 UI。優先度：中｜加入：2026-12-13
- [x] **（已加 `/admin/users` 與管理頁：搜尋、改角色、停用、重設密碼產生臨時密碼；不能停用或降級自己、至少保留一個啟用中的管理員）管理後台使用者管理**：列表、停用、改角色、重設密碼（目前只能用 `scripts/create_admin` 或直接改 DB）。可併入上方「前端 → 管理後台」。優先度：中｜加入：2026-12-13
- [ ] **忘記密碼 / Email 驗證**：註冊不驗證 Email，一般會員忘記密碼無法自助重設（需寄信設定）。優先度：低｜加入：2026-12-13
- [x] **（已加 `features/auth/expiry.ts`：到期前 5 分鐘提示、到期自動登出）前端追蹤 token 到期**：`expires_in` 在 `frontend/src/api/adapters.ts:39-44` 被忽略。建議：記錄到期時間，到期前提示或自動登出，避免操作到一半才 401。優先度：低｜加入：2026-12-13
- [ ] **結構化日誌與 request id**：`backend/src/main.py:17` 只用 basicConfig。建議：每個請求帶 request id（回應標頭 + 日誌），方便追查爬蟲、webhook 問題。優先度：低｜加入：2026-12-13
- [x] **各頁標題 / meta**（`hooks/use-document-title.ts`，個股頁為「2330 台積電｜StockPulse」）：SPA 沒有逐頁 `<title>`，`/stocks/{symbol}` 分享或從 PFT 連過來時都顯示同一標題。建議：路由 `handle` 或 hook 設定 `document.title`（例如「2330 台積電｜StockPulse」）。優先度：低｜加入：2026-12-13
