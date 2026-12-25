# CLAUDE.md — StockPulse

台股資訊整合網站。架構與啟動方式見 `README.md`，Webhook 見 `docs/webhooks.md`。待辦見 `doc/todo` 分支的 `TODO.md`。

## 慣例

- 回覆、文件、介面文字使用繁體中文；程式識別字與 API 欄位（snake_case）維持英文
- Git：程式與文件直接在 `main` 上 commit；只在使用者要求時 commit，不主動 push
- 待辦事項只在 `doc/todo` 分支維護（`TODO.md`，main 上沒有這個檔案）。完成程式後，到 `doc/todo` 分支勾選並 commit；之後若有其他文件分支，用 `doc/<名稱>` 命名
- commit 訊息用中文：第一行摘要，空一行後條列重點
- 提交前：前端 `npm run typecheck`、`npm run lint`、`npm test`；後端 `pytest`
