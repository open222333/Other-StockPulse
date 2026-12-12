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

- [ ] 排程 / 背景任務（APScheduler），每個來源記錄執行結果給後台「爬蟲狀態」
- [ ] **股票主檔**：代號、名稱、簡稱、市場、產業、上市日（證交所、櫃買 OpenAPI）
- [ ] **每日收盤價**：開高低收、成交量（證交所、櫃買 OpenAPI）；保留歷史
- [ ] **除權息 / 分割 / 減資**：除權息日、現金股利（每股）、股票股利（配股比例）、發放日；分割 / 減資比例與生效日（證交所、櫃買、公開資訊觀測站）
- [ ] 三大法人買賣超
- [ ] 公開資訊觀測站重大訊息 / 公告
- [ ] 新聞：只存標題、摘要、來源連結、發布時間，不存全文
- [ ] 爬蟲遵守使用條款與 robots.txt：請求間隔、重試退避、User-Agent；頻率可在後台調整
- [ ] 外部推送（inbound）新增專用類型：新聞、公告等

## 後端 API

統一規則（與 PFT 一致，見下方「與 PFT 串接」）：

- 股票識別一律用「市場 + 代號」：`TWSE` / `2330`、`TPEX` / `6488`
- 價格、金額、比例以**字串**傳遞（`"612.0000"`），資料庫用 `NUMERIC`，不用 float
- 日期為台北時間交易日 `YYYY-MM-DD`；時間戳以 UTC 儲存
- 列表 `{items, total, page, page_size}`，錯誤 `{detail}`

項目：

- [ ] 資料表：股票主檔、每日行情、除權息 / 公司行動、法人買賣超、公告、新聞、事件、AI 摘要、自選股、通知
- [ ] 公開端點（免登入、唯讀、速率限制與快取）：
  - [ ] 股票主檔搜尋：代號、名稱、市場
  - [ ] 批次收盤價：多個代號 × 日期區間（PFT 每天收盤後打一次）
  - [ ] 除權息 / 分割 / 減資行事曆：依日期區間、依代號
  - [ ] 市場動態、新聞、事件、法人籌碼、AI 摘要
- [ ] 需登入：自選股、通知；需 admin：資料來源、爬蟲、AI 設定
- [ ] Hybrid Search：代號 / 名稱精確比對 + 語意搜尋（前端頂欄搜尋、⌘K）
- [ ] 新聞向量化：跨來源事件歸併與去重
- [ ] （選用）API key：給 PFT 等外部程式識別身分、放寬速率限制；唯讀
- [ ] （選用）個人 API token：權限只到「自選股」，可撤銷；給 PFT 同步持股代號用（不收股數、金額）

## 前端

- [ ] 路由分三區：公開（allowGuest）、需登入（`<RequireAuth />`）、管理員（新增 `<RequireRole roles={['admin']} />`）；`nav.ts` 重排
- [ ] 註冊頁
- [ ] 公開頁：首頁（市場動態）、新聞列表、個股頁、法人籌碼、事件追蹤、AI 摘要；移除模板範例頁 projects / analytics / charts
- [ ] 個股頁：收盤價走勢、除權息紀錄、相關公告與新聞事件
- [ ] 會員：自選股、追蹤通知設定（含 webhook 管理：secret 只顯示一次、測試推送、送出紀錄、重新啟用）
- [ ] 管理後台：資料來源、外部推送來源、爬蟲狀態 / 收件紀錄、AI 摘要設定
- [ ] 前端改接真實後端（`VITE_API_MOCK=false`），mock 補上新端點

## 會員通知

- [ ] 自選股完成後，在公告、新聞事件、法人資料寫入處呼叫 `dispatch(..., user_ids=追蹤者)`
- [ ] `docs/webhooks.md` 補上各事件的 `data` 欄位

## 合規

- [ ] 全站移除「建議買進 / 賣出」、目標價、評等等字眼；AI 摘要提示詞禁止產出買賣建議
- [ ] 頁尾與 AI 摘要區加免責聲明；AI 摘要標明原始來源
- [ ] 不接收任何使用者的持股數量或金額（與 PFT 串接時亦同）

## 與 PFT 串接

PFT（`Other-PersonalFinanceTracker`）：個人自架的財務管理系統，私密、單一使用者。對應 PFT `TODO.md`「與 StockPulse 串接」。

原則：**兩個系統獨立，只由 PFT 後端向 StockPulse 讀取公開資料**；PFT 的持股、金額不送進 StockPulse。

StockPulse 這邊要做的（上方各節已列入，這裡彙整）：

- [ ] 股票主檔與每日收盤價匯入
- [ ] 公開端點：股票主檔搜尋、批次收盤價、除權息 / 分割 / 減資行事曆
- [x] 個股頁網址定案：`/stocks/{symbol}`（PFT 持股頁會連過來）
- [ ] `docs/stockpulse-integration.md`：端點、欄位、錯誤格式、速率限制（與 PFT 的同名文件對應）
- [ ] docker-compose 加具名網路（例如 `stockpulse`），讓 PFT 的 API 容器加入後以 `http://api:8000` 連線
- [ ] （選用）唯讀 API key；（選用）只限自選股的個人 API token

注意：

- PFT 由後端呼叫 StockPulse，不從瀏覽器呼叫，StockPulse 不需為 PFT 開 CORS
- PFT 收不到 StockPulse 的 outbound webhook（只接受 https、不可指向本機 / 內網），由 PFT 定時抓取；不為此放寬 SSRF 限制
- 埠號：StockPulse 維持 8080 / 8000 / 5432，PFT 改用 8081 / 8001 / 5433

## 驗證

- [ ] 未登入可瀏覽所有公開頁且不呼叫需驗證的 API；未登入進自選股導向登入
- [ ] 一般會員進不了 `/admin`（前後端都擋）
- [ ] 公開端點的金額欄位全為字串、日期格式正確（PFT 依賴）
- [ ] 事件歸併與搜尋結果抽查
- [ ] 前端 typecheck / lint / test / build、後端單元與整合測試通過
