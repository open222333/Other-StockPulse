const dateTime = new Intl.DateTimeFormat('zh-TW', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Taipei' })
const relative = new Intl.RelativeTimeFormat('zh-TW', { numeric: 'auto' })

/** 時間戳一律以台北時間顯示（不依瀏覽器時區） */
export const formatDateTime = (iso: string) => dateTime.format(new Date(iso))

export function formatRelative(iso: string, now = Date.now()): string {
  const diff = (new Date(iso).getTime() - now) / 1000
  const units: [Intl.RelativeTimeFormatUnit, number][] = [
    ['year', 31536000],
    ['month', 2592000],
    ['day', 86400],
    ['hour', 3600],
    ['minute', 60],
  ]
  for (const [unit, sec] of units) if (Math.abs(diff) >= sec) return relative.format(Math.round(diff / sec), unit)
  return '剛剛'
}

export const formatNumber = (n: number) => new Intl.NumberFormat('zh-TW').format(n)

// ── 台股 ──
// 後端的價格、金額為字串（"612.0000"）；只在顯示時轉數字，不拿來做金額運算。

const EMPTY = '—'
const toNum = (v: string | number | null | undefined) => (v === null || v === undefined || v === '' ? null : Number(v))

/** 股價：兩位小數（"612.0000" → "612.00"） */
export function formatPrice(v: string | number | null | undefined, digits = 2): string {
  const n = toNum(v)
  return n === null || Number.isNaN(n)
    ? EMPTY
    : n.toLocaleString('zh-TW', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

/** 漲跌：帶正負號（"+7.00"、"-0.50"、"0.00"） */
export function formatChange(v: string | number | null | undefined, digits = 2): string {
  const n = toNum(v)
  if (n === null || Number.isNaN(n)) return EMPTY
  return `${n > 0 ? '+' : ''}${formatPrice(n, digits)}`
}

/** 漲跌幅（"1.33" → "+1.33%"） */
export function formatPercent(v: string | number | null | undefined): string {
  const n = toNum(v)
  return n === null || Number.isNaN(n) ? EMPTY : `${formatChange(n)}%`
}

/** 漲跌方向：台股慣例紅漲綠跌 */
export function changeTone(v: string | number | null | undefined): 'up' | 'down' | 'flat' {
  const n = toNum(v)
  return !n ? 'flat' : n > 0 ? 'up' : 'down'
}

export const TONE_CLASS = {
  up: 'text-red-600 dark:text-red-400',
  down: 'text-green-600 dark:text-green-400',
  flat: 'text-muted-foreground',
} as const

/** 股數 → 張（1 張 = 1000 股），例如 25,000,000 股 → "25,000 張" */
export function formatLots(shares: number | null | undefined): string {
  if (shares === null || shares === undefined) return EMPTY
  return `${formatNumber(Math.round(shares / 1000))} 張`
}

/** 帶正負號的張數（法人買賣超） */
export function formatNetLots(shares: number): string {
  const lots = Math.round(shares / 1000)
  return `${lots > 0 ? '+' : ''}${formatNumber(lots)}`
}

/** 金額（元）→ 億 / 萬（"15300000000" → "153.00 億"） */
export function formatAmount(v: string | number | null | undefined): string {
  const n = toNum(v)
  if (n === null || Number.isNaN(n)) return EMPTY
  if (Math.abs(n) >= 1e8) return `${(n / 1e8).toLocaleString('zh-TW', { maximumFractionDigits: 2, minimumFractionDigits: 2 })} 億`
  if (Math.abs(n) >= 1e4) return `${(n / 1e4).toLocaleString('zh-TW', { maximumFractionDigits: 0 })} 萬`
  return formatNumber(n)
}

/** 每股金額 / 比例：去掉多餘的 0（"5.00000000" → "5"、"0.13300000" → "0.133"） */
export function formatRatio(v: string | null | undefined): string {
  if (!v) return EMPTY
  const n = Number(v)
  return Number.isNaN(n) ? v : n.toLocaleString('zh-TW', { maximumFractionDigits: 8 })
}

/** 交易日（YYYY-MM-DD，台北日期）→ "2026/12/11 (五)"；不經過 Date 時區轉換 */
export function formatTradeDate(d: string | null | undefined, withWeekday = true): string {
  if (!d) return EMPTY
  const [y, m, day] = d.split('-').map(Number)
  const base = `${y}/${String(m).padStart(2, '0')}/${String(day).padStart(2, '0')}`
  if (!withWeekday) return base
  const w = '日一二三四五六'[new Date(Date.UTC(y, m - 1, day)).getUTCDay()]
  return `${base} (${w})`
}

/** 台北時間今天（YYYY-MM-DD） */
export function taipeiToday(now = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Taipei' }).format(now)
}

/** YYYY-MM-DD 加減天數 */
export function addDays(d: string, days: number): string {
  const [y, m, day] = d.split('-').map(Number)
  return new Date(Date.UTC(y, m - 1, day + days)).toISOString().slice(0, 10)
}
