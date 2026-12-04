# CLAUDE.md — StockPulse

台股資訊整合網站。架構與啟動方式見 `README.md`，待辦見 `TODO.md`，Webhook 見 `docs/webhooks.md`。

## 慣例

- 回覆、文件、介面文字使用繁體中文；程式識別字與 API 欄位（snake_case）維持英文
- Git：直接在 `main` 上 commit，不另開分支；只在使用者要求時 commit，不主動 push
- commit 訊息用中文：第一行摘要，空一行後條列重點
- 提交前：前端 `npm run typecheck`、`npm run lint`、`npm test`；後端 `pytest`
