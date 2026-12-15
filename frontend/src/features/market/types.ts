/**
 * 台股資料（對應後端 /api/v1 公開端點）。
 * 價格、金額、比例為字串（"612.0000"），顯示時用 lib/format 的 formatPrice 等，不要自行 parseFloat 後再運算。
 */
export type Market = 'TWSE' | 'TPEX'

export const MARKET_LABELS: Record<Market, string> = { TWSE: '上市', TPEX: '上櫃' }

export interface Stock {
  symbol: string
  market: Market
  name: string
  short_name: string
  kind: 'stock' | 'etf'
  industry: string | null
  listed_date: string | null
  is_active: boolean
}

export interface Price {
  trade_date: string
  open: string | null
  high: string | null
  low: string | null
  close: string | null
  change: string | null
  /** 成交股數 */
  volume: number | null
  /** 成交金額（元） */
  turnover: string | null
  transactions: number | null
}

export interface StockPrices {
  symbol: string
  market: Market
  items: Price[]
}

export type CorporateActionType = 'dividend' | 'split' | 'capital_reduction'

export const ACTION_LABELS: Record<CorporateActionType, string> = {
  dividend: '除權息',
  split: '分割',
  capital_reduction: '減資',
}

export interface CorporateAction {
  id: string
  symbol: string
  market: Market
  name: string
  action_type: CorporateActionType
  ex_date: string
  cash_dividend: string | null
  stock_dividend_ratio: string | null
  ratio: string | null
  payment_date: string | null
  effective_date: string | null
  source: string
  note: string
}

export interface Institutional {
  symbol: string
  market: Market
  name: string
  trade_date: string
  foreign_net: number
  trust_net: number
  dealer_net: number
  total_net: number
}

export interface Announcement {
  id: string
  source: string
  symbol: string | null
  company_name: string
  title: string
  content: string
  clause: string
  fact_date: string | null
  url: string | null
  published_at: string
}

export interface NewsItem {
  id: string
  source: string
  url: string
  title: string
  summary: string
  symbols: string[]
  published_at: string
}

export interface Mover {
  symbol: string
  market: Market
  name: string
  close: string | null
  change: string | null
  change_percent: string | null
  volume: number | null
}

export interface MarketStat {
  market: Market
  trade_date: string | null
  up: number
  down: number
  unchanged: number
  turnover: string
}

export interface MarketOverview {
  trade_date: string | null
  markets: MarketStat[]
  gainers: Mover[]
  losers: Mover[]
  most_active: Mover[]
}
