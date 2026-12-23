#!/bin/sh
# 合規檢查：網站定位為「資訊整合」，程式與介面文字不可出現投資建議用語（台灣提供個股買賣建議需投顧執照）。
# 只檢查我們自己寫的程式與文件；外部新聞標題等第三方內容不在此列。
# 用法：sh scripts/check-compliance.sh（CI 會執行；找到時以非 0 結束）
set -eu
cd "$(dirname "$0")/.."
PATTERN='建議買進|建議賣出|買進建議|賣出建議|目標價|投資評等|強力買進|推薦買進|推薦賣出|應該買進|應該賣出|買點|賣點'
if grep -rnE "$PATTERN" \
    --include='*.ts' --include='*.tsx' --include='*.py' --include='*.html' --include='*.md' \
    frontend/src frontend/index.html backend/src docs README.md; then
  echo '發現投資建議用語，請改寫（見 TODO.md「合規」）' >&2
  exit 1
fi
echo '合規檢查通過'
