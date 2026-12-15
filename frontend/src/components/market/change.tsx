import type { ReactNode } from 'react'

import { changeTone, formatChange, formatPercent, TONE_CLASS } from '@/lib/format'
import { cn } from '@/lib/utils'

/** 漲跌（紅漲綠跌）。percent 有值時一併顯示漲跌幅；percentOnly 只顯示漲跌幅（窄欄位用）。 */
export function Change({ value, percent, percentOnly, className }: { value: string | null; percent?: string | null; percentOnly?: boolean; className?: string }) {
  const tone = changeTone(value)
  return (
    <span className={cn('whitespace-nowrap tabular-nums', TONE_CLASS[tone], className)} title={percentOnly ? formatChange(value) : undefined}>
      {tone === 'up' ? '▲ ' : tone === 'down' ? '▼ ' : ''}
      {percentOnly ? formatPercent(percent) : formatChange(value)}
      {!percentOnly && percent !== undefined && <span className="ml-1">({formatPercent(percent)})</span>}
    </span>
  )
}

/** 法人買賣超等帶正負號的整數（紅買綠賣） */
export function Signed({ value, children }: { value: number; children: ReactNode }) {
  return <span className={cn('tabular-nums', TONE_CLASS[changeTone(value)])}>{children}</span>
}
