import { cn } from '@/lib/utils'

export const DISCLAIMER = '本網站僅提供資訊整合，不構成任何投資建議；資料以各來源公告為準，投資前請自行判斷並承擔風險。'

/** 全站頁尾免責聲明與資料來源 */
export function SiteFooter({ className }: { className?: string }) {
  return (
    <footer className={cn('text-muted-foreground border-t pt-4 text-xs leading-relaxed', className)}>
      <p>{DISCLAIMER}</p>
      <p>資料來源：臺灣證券交易所、證券櫃檯買賣中心、公開資訊觀測站開放資料；新聞僅提供標題、摘要與原文連結。</p>
    </footer>
  )
}
