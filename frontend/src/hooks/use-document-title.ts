import { useEffect } from 'react'

import { env } from '@/config/env'

/** 設定瀏覽器分頁標題：「2330 台積電｜StockPulse」；title 為空時只顯示站名 */
export function useDocumentTitle(title: string | undefined) {
  useEffect(() => {
    document.title = title ? `${title}｜${env.appName}` : env.appName
  }, [title])
}
