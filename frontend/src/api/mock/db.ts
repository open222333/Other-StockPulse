/**
 * Mock 資料（記憶體內，重新整理即重置）。欄位與後端 /api/v1 回應一致（見 features/market/types.ts）。
 * 股價以固定亂數種子產生，日期以「台北今天」往前推，讓個股頁的預設區間一定有資料。
 */
import type { CrawlerJob, CrawlerRun, InboundEvent, InboundSource, InboundType } from '@/features/admin/api'
import type { Announcement, CorporateAction, Institutional, NewsItem, Price, Stock } from '@/features/market/types'
import type { Delivery, Webhook, WebhookEvent } from '@/features/member/api'
import { addDays, taipeiToday } from '@/lib/format'

import type { User } from '../types'

export const USERS: (User & { password: string; is_active?: boolean })[] = [
  { id: 'u_1', username: 'admin', name: '系統管理員', email: 'admin@example.com', role: 'admin', password: 'admin' },
  { id: 'u_2', username: 'viewer', name: '一般會員', email: 'viewer@example.com', role: 'viewer', password: 'viewer' },
]

const STOCKS: Stock[] = [
  ['2330', 'TWSE', '台灣積體電路製造股份有限公司', '台積電', 'stock', '半導體業', '1994-09-05'],
  ['2317', 'TWSE', '鴻海精密工業股份有限公司', '鴻海', 'stock', '其他電子業', '1991-06-18'],
  ['2454', 'TWSE', '聯發科技股份有限公司', '聯發科', 'stock', '半導體業', '2001-07-23'],
  ['1101', 'TWSE', '台灣水泥股份有限公司', '台泥', 'stock', '水泥工業', '1962-02-09'],
  ['2603', 'TWSE', '長榮海運股份有限公司', '長榮', 'stock', '航運業', '1987-09-21'],
  ['0050', 'TWSE', '元大台灣卓越50證券投資信託基金', '元大台灣50', 'etf', null, null],
  ['6488', 'TPEX', '環球晶圓股份有限公司', '環球晶', 'stock', '半導體業', '2015-09-25'],
  ['8069', 'TPEX', '元太科技工業股份有限公司', '元太', 'stock', '光電業', '2003-01-13'],
  ['5347', 'TPEX', '世界先進積體電路股份有限公司', '世界', 'stock', '半導體業', '1998-03-27'],
].map(([symbol, market, name, short_name, kind, industry, listed_date]) => ({
  symbol: symbol!,
  market: market as Stock['market'],
  name: name!,
  short_name: short_name!,
  kind: kind as Stock['kind'],
  industry,
  listed_date,
  is_active: true,
}))

const BASE_PRICE: Record<string, number> = {
  '2330': 600, '2317': 180, '2454': 1300, '1101': 33, '2603': 200, '0050': 190, '6488': 420, '8069': 220, '5347': 100,
}

function seededRandom(seed: number) {
  return () => {
    seed = (seed * 1664525 + 1013904223) % 4294967296
    return seed / 4294967296
  }
}

/** 最近 n 個交易日（略過週末），由舊到新 */
function tradingDays(today: string, n: number): string[] {
  const out: string[] = []
  let d = today
  while (out.length < n) {
    const [y, m, day] = d.split('-').map(Number)
    const w = new Date(Date.UTC(y, m - 1, day)).getUTCDay()
    if (w !== 0 && w !== 6) out.push(d)
    d = addDays(d, -1)
  }
  return out.reverse()
}

const tick = (p: number) => (p >= 1000 ? 5 : p >= 500 ? 1 : p >= 100 ? 0.5 : p >= 50 ? 0.1 : 0.05)
const round = (p: number) => Math.round(p / tick(p)) * tick(p)
const fixed = (n: number) => n.toFixed(4)

export function createDb(today = taipeiToday()) {
  const rand = seededRandom(42)
  const days = tradingDays(today, 260)
  const prices: Record<string, Price[]> = {}
  for (const s of STOCKS) {
    let close = BASE_PRICE[s.symbol]
    prices[s.symbol] = days.map((trade_date) => {
      const prev = close
      close = round(Math.max(1, prev * (1 + (rand() - 0.49) * 0.05)))
      const open = round(prev * (1 + (rand() - 0.5) * 0.01))
      const high = Math.max(open, close) + tick(close) * Math.floor(rand() * 4)
      const low = Math.max(tick(close), Math.min(open, close) - tick(close) * Math.floor(rand() * 4))
      const volume = Math.round((2_000 + rand() * 30_000) * 1000)
      return {
        trade_date,
        open: fixed(open),
        high: fixed(high),
        low: fixed(low),
        close: fixed(close),
        change: fixed(close - prev),
        volume,
        turnover: String(Math.round(volume * close)),
        transactions: Math.round(volume / 1500),
      }
    })
  }
  const last = days[days.length - 1]

  const actions: CorporateAction[] = [
    { symbol: '2330', ex_date: addDays(today, 5), cash_dividend: '5.00000000', note: '除息' },
    { symbol: '0050', ex_date: addDays(today, 12), cash_dividend: '1.00000000', note: '除息' },
    { symbol: '6488', ex_date: addDays(today, -20), cash_dividend: '4.50000000', note: '除息' },
    { symbol: '2603', ex_date: addDays(today, -60), cash_dividend: '10.00000000', note: '除息' },
  ].map((a, i) => {
    const s = STOCKS.find((x) => x.symbol === a.symbol)!
    return {
      id: `cav_${i}`,
      market: s.market,
      name: s.short_name,
      action_type: 'dividend',
      stock_dividend_ratio: null,
      ratio: null,
      payment_date: null,
      effective_date: null,
      source: `${s.market.toLowerCase()}_exright`,
      ...a,
    }
  })

  const institutional: Institutional[] = STOCKS.map((s) => {
    const f = Math.round((rand() - 0.45) * 20_000) * 1000
    const t = Math.round((rand() - 0.5) * 3_000) * 1000
    const d = Math.round((rand() - 0.5) * 2_000) * 1000
    return { symbol: s.symbol, market: s.market, name: s.short_name, trade_date: last, foreign_net: f, trust_net: t, dealer_net: d, total_net: f + t + d }
  })

  const at = (daysAgo: number, hour: number) => `${addDays(today, -daysAgo)}T${String(hour).padStart(2, '0')}:00:00Z`
  const announcements: Announcement[] = [
    ['2330', '台積電', '本公司董事會決議股利分派', 0, 9],
    ['6488', '環球晶', '公告本公司取得機器設備', 1, 8],
    ['2317', '鴻海', '公告本公司子公司取得使用權資產', 2, 10],
  ].map(([symbol, company_name, title, ago, hour], i) => ({
    id: `ann_${i}`,
    source: 'twse_mops',
    symbol: symbol as string,
    company_name: company_name as string,
    title: title as string,
    content: '1.事實發生日：（mock 資料）',
    clause: '第51款',
    fact_date: addDays(today, -(ago as number)),
    url: null,
    published_at: at(ago as number, hour as number),
  }))

  const news: NewsItem[] = [
    ['台積電先進製程需求強勁', ['2330'], 0],
    ['航運運價回落，長榮關注旺季', ['2603'], 1],
    ['ETF 配息季開跑', ['0050'], 2],
  ].map(([title, symbols, ago], i) => ({
    id: `nws_${i}`,
    source: '範例新聞',
    url: `https://news.example.com/${i}`,
    title: title as string,
    summary: '（mock 資料）新聞摘要',
    symbols: symbols as string[],
    published_at: at(ago as number, 6),
  }))

  const jobs: Omit<CrawlerJob, 'last_run' | 'next_run_at'>[] = [
    ['stocks', '股票主檔', '上市、上櫃公司基本資料（證交所、櫃買 OpenAPI）', '20 7 * * 1-5'],
    ['prices', '每日收盤價', '上市、上櫃每日收盤行情（證交所、櫃買 OpenAPI，只提供最新交易日）', '40 14,15,17 * * 1-5'],
    ['corporate_actions', '除權除息', '除權除息預告表（證交所、櫃買 OpenAPI）', '10 18 * * 1-5'],
    ['institutional', '三大法人', '三大法人買賣超（證交所 T86、櫃買 OpenAPI）', '50 16,18 * * 1-5'],
    ['announcements', '重大訊息', '上市、上櫃公司重大訊息（公開資訊觀測站，經證交所、櫃買 OpenAPI）', '*/30 7-22 * * *'],
    ['news', '新聞', '新聞 RSS / Atom（只存標題、摘要、連結與時間）', '*/20 6-23 * * *'],
  ].map(([name, title, description, schedule]) => ({
    name: name!,
    title: title!,
    description: description!,
    schedule: schedule!,
    enabled: true,
    config: name === 'news' ? { feeds: [], summary_limit: 300 } : {},
  }))
  const runs: CrawlerRun[] = [
    { id: 'run_1', job: 'prices', status: 'success', trigger: 'schedule', rows: 1890, message: `TWSE：${last} 共 1050 檔；TPEX：${last} 共 840 檔`, started_at: at(1, 7), finished_at: at(1, 7) },
    { id: 'run_2', job: 'institutional', status: 'failed', trigger: 'schedule', rows: 1050, message: 'TWSE：共 1050 檔；TPEX 失敗：HTTP 503（已重試 3 次）', started_at: at(1, 8), finished_at: at(1, 8) },
    { id: 'run_3', job: 'news', status: 'skipped', trigger: 'schedule', rows: 0, message: '未設定新聞來源（管理後台 → 爬蟲 → 新聞 → 新增 RSS 來源）', started_at: at(1, 9), finished_at: at(1, 9) },
  ]

  const inboundTypes: InboundType[] = [
    { type: 'document.upsert', description: '新增或更新一份文件（切塊並產生向量，可供搜尋）' },
    { type: 'news.upsert', description: '新增一則新聞（標題、摘要、連結、時間；同網址只存一次）' },
    { type: 'announcement.upsert', description: '新增一則公告（同一來源同 external_id 只存一次）' },
    { type: 'corporate_action.upsert', description: '新增或更新一筆除權息 / 分割 / 減資（股票須已在主檔）' },
  ]
  const sources: (InboundSource & { secret: string })[] = []
  const events: Record<string, InboundEvent[]> = {}
  // 會員：自選股（username → 代號，依順序）、webhook（含 owner 與 secret）、送出紀錄
  const watchlists: Record<string, string[]> = { viewer: ['2330', '2317'] }
  const webhooks: (Webhook & { owner: string; secret: string })[] = []
  const deliveries: Record<string, Delivery[]> = {}
  const webhookEvents: WebhookEvent[] = [
    { event: 'announcement.created', description: '自選股有新的重大訊息 / 公告（公開資訊觀測站）' },
    { event: 'news.created', description: '自選股有新的新聞（標題、摘要與來源連結）' },
    { event: 'institutional.changed', description: '自選股當日三大法人買賣超公布' },
    { event: 'corporate_action.created', description: '自選股有新的除權息 / 分割 / 減資公告' },
  ]

  return {
    users: USERS.map((u) => ({ ...u })), // 複製，避免測試間互相影響（改密碼、改角色）
    stocks: STOCKS,
    prices,
    actions,
    institutional,
    announcements,
    news,
    jobs,
    runs,
    inboundTypes,
    sources,
    events,
    watchlists,
    webhooks,
    deliveries,
    webhookEvents,
    seq: 100,
  }
}

export type MockDb = ReturnType<typeof createDb>
