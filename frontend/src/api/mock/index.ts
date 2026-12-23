/**
 * Mock API：VITE_API_MOCK=true 時取代 fetch，不需後端即可開發。端點與回應格式比照後端 /api/v1。
 * 新增資源：在這裡加 router.on(...)，資料放 db.ts。
 *
 * 權限模擬：publicRead=true（預設，對應訪客模式）時 GET 不需登入；其餘方法需登入；/admin/* 需 admin。
 */
import type { CrawlerJob } from '@/features/admin/api'
import type { Delivery, Webhook } from '@/features/member/api'
import { addDays, taipeiToday } from '@/lib/format'

import type { Transport } from '../client'
import { createDb, type MockDb } from './db'
import { MockRouter, error, json } from './router'

const TOKEN_PREFIX = 'mock-token:'

function page<T>(rows: T[], query: URLSearchParams, defaultSize = 20) {
  const p = Math.max(1, Number(query.get('page') ?? 1))
  const size = Math.min(200, Math.max(1, Number(query.get('page_size') ?? defaultSize)))
  return json({ items: rows.slice((p - 1) * size, p * size), total: rows.length, page: p, page_size: size })
}

const pct = (change: string | null, close: string | null) => {
  if (change === null || close === null) return null
  const prev = Number(close) - Number(change)
  return prev > 0 ? ((Number(change) / prev) * 100).toFixed(2) : null
}

export function createMockTransport({ latencyMs = 300, db = createDb(), publicRead = true }: { latencyMs?: number; db?: MockDb; publicRead?: boolean } = {}): Transport {
  const router = new MockRouter()

  const currentUser = (headers: Headers) => {
    const auth = headers.get('Authorization') ?? ''
    const username = auth.startsWith(`Bearer ${TOKEN_PREFIX}`) ? auth.slice(`Bearer ${TOKEN_PREFIX}`.length) : ''
    return db.users.find((u) => u.username === username)
  }
  const publicUser = ({ password: _password, ...u }: (typeof db.users)[number]) => u
  const stockOf = (symbol: string) => db.stocks.find((s) => s.symbol === symbol.toUpperCase())

  // ── auth ──
  router.on('POST', '/auth/login', ({ body }) => {
    const { username, password } = (body ?? {}) as Record<string, string>
    const name = username?.trim().toLowerCase()
    const user = db.users.find((u) => (u.username === name || u.email === name) && u.password === password)
    if (!user || user.is_active === false) return error(401, '帳號或密碼錯誤')
    return json({ access_token: TOKEN_PREFIX + user.username, expires_in: 7 * 86400, user: publicUser(user) })
  })
  router.on('POST', '/auth/register', ({ body }) => {
    const { username, password, email, name } = (body ?? {}) as Record<string, string | undefined>
    if (!username || !/^[A-Za-z0-9_.-]{3,32}$/.test(username) || !password || password.length < 8) {
      return json({ detail: [{ loc: ['body', 'username'], msg: '帳號或密碼格式不符' }] }, 422)
    }
    if (db.users.some((u) => u.username.toLowerCase() === username.toLowerCase() || (email && u.email === email.toLowerCase()))) {
      return error(409, '帳號或 Email 已被使用')
    }
    const user = { id: `u_${++db.seq}`, username, name: name || username, email: email?.toLowerCase(), role: 'viewer' as const, password }
    db.users.push(user)
    return json({ access_token: TOKEN_PREFIX + user.username, expires_in: 7 * 86400, user: publicUser(user) }, 201)
  })
  router.on('POST', '/auth/change-password', ({ headers, body }) => {
    const user = currentUser(headers)
    if (!user) return error(401, '未登入或登入已過期')
    const { old_password, new_password } = (body ?? {}) as Record<string, string>
    if (user.password !== old_password) return error(400, '目前密碼不正確')
    if (!new_password || new_password.length < 8) return json({ detail: [{ loc: ['body', 'new_password'], msg: '至少 8 個字元' }] }, 422)
    user.password = new_password
    return json({ access_token: TOKEN_PREFIX + user.username, expires_in: 7 * 86400, user: publicUser(user) })
  })
  router.on('GET', '/auth/me', ({ headers }) => {
    const user = currentUser(headers)
    return user ? json(publicUser(user)) : error(401, '未登入或登入已過期')
  })

  // ── 公開台股資料 ──
  router.on('GET', '/market/overview', ({ query }) => {
    const limit = Number(query.get('limit') ?? 10)
    const latest = db.stocks.map((s) => ({ s, p: db.prices[s.symbol].at(-1)! }))
    const tradeDate = latest[0]?.p.trade_date ?? null
    const movers = latest
      .filter(({ s }) => s.kind === 'stock')
      .map(({ s, p }) => ({ symbol: s.symbol, market: s.market, name: s.short_name, close: p.close, change: p.change, change_percent: pct(p.change, p.close), volume: p.volume }))
    const markets = (['TWSE', 'TPEX'] as const).map((m) => {
      const rows = latest.filter(({ s }) => s.market === m).map(({ p }) => p)
      return {
        market: m,
        trade_date: tradeDate,
        up: rows.filter((p) => Number(p.change) > 0).length,
        down: rows.filter((p) => Number(p.change) < 0).length,
        unchanged: rows.filter((p) => Number(p.change) === 0).length,
        turnover: String(rows.reduce((a, p) => a + Number(p.turnover ?? 0), 0)),
      }
    })
    const byPct = [...movers].sort((a, b) => Number(b.change_percent) - Number(a.change_percent))
    return json({
      trade_date: tradeDate,
      markets,
      gainers: byPct.filter((m) => Number(m.change) > 0).slice(0, limit),
      losers: byPct.reverse().filter((m) => Number(m.change) < 0).slice(0, limit),
      most_active: [...movers].sort((a, b) => (b.volume ?? 0) - (a.volume ?? 0)).slice(0, limit),
    })
  })
  router.on('GET', '/stocks', ({ query }) => {
    const q = (query.get('q') ?? '').trim().toLowerCase()
    let rows = db.stocks.filter((s) => !q || s.symbol.toLowerCase().startsWith(q) || s.name.toLowerCase().includes(q) || s.short_name.toLowerCase().includes(q))
    for (const key of ['market', 'kind'] as const) {
      const v = query.get(key)
      if (v) rows = rows.filter((s) => s[key] === v)
    }
    rows = [...rows].sort((a, b) => Number(b.symbol.toLowerCase() === q) - Number(a.symbol.toLowerCase() === q) || a.symbol.localeCompare(b.symbol))
    return page(rows, query)
  })
  router.on('GET', '/stocks/:symbol', ({ params }) => {
    const s = stockOf(params.symbol)
    return s ? json(s) : error(404, `找不到股票 ${params.symbol.toUpperCase()}`)
  })
  router.on('GET', '/stocks/:symbol/prices', ({ params, query }) => {
    const s = stockOf(params.symbol)
    if (!s) return error(404, `找不到股票 ${params.symbol.toUpperCase()}`)
    const end = query.get('end') ?? taipeiToday()
    const start = query.get('start') ?? addDays(end, -365)
    return json({ symbol: s.symbol, market: s.market, items: db.prices[s.symbol].filter((p) => p.trade_date >= start && p.trade_date <= end) })
  })
  router.on('GET', '/prices', ({ query }) => {
    const codes = [...new Set((query.get('symbols') ?? '').split(',').map((x) => x.trim().toUpperCase().split(':').pop()!).filter(Boolean))].sort()
    if (!codes.length) return error(422, 'symbols 不可為空')
    const end = query.get('end') ?? taipeiToday()
    const start = query.get('start') ?? addDays(end, -7)
    const found = codes.map(stockOf).filter((s) => !!s)
    return json({
      items: found.flatMap((s) => db.prices[s.symbol].filter((p) => p.trade_date >= start && p.trade_date <= end).map((p) => ({ ...p, symbol: s.symbol, market: s.market }))),
      stocks: found,
      missing: codes.filter((c) => !stockOf(c)),
    })
  })
  router.on('GET', '/corporate-actions', ({ query }) => {
    const today = taipeiToday()
    const start = query.get('start') ?? addDays(today, -30)
    const end = query.get('end') ?? addDays(today, 60)
    const symbol = query.get('symbol')?.toUpperCase()
    const type = query.get('type')
    const rows = db.actions
      .filter((a) => a.ex_date >= start && a.ex_date <= end && (!symbol || a.symbol === symbol) && (!type || a.action_type === type))
      .sort((a, b) => a.ex_date.localeCompare(b.ex_date))
    return page(rows, query, 50)
  })
  router.on('GET', '/institutional', ({ query }) => {
    const symbol = query.get('symbol')?.toUpperCase()
    const market = query.get('market')
    const date = query.get('date')
    const sort = (query.get('sort') ?? 'total_net') as 'total_net'
    const dir = query.get('order') === 'asc' ? 1 : -1
    const rows = db.institutional
      .filter((r) => (!symbol || r.symbol === symbol) && (!market || r.market === market) && (!date || r.trade_date === date))
      .sort((a, b) => (a[sort] - b[sort]) * dir)
    return page(rows, query, 50)
  })
  router.on('GET', '/announcements', ({ query }) => {
    const symbol = query.get('symbol')?.toUpperCase()
    const q = query.get('q') ?? ''
    return page(db.announcements.filter((a) => (!symbol || a.symbol === symbol) && (!q || a.title.includes(q) || a.company_name.includes(q))), query)
  })
  router.on('GET', '/news', ({ query }) => {
    const symbol = query.get('symbol')?.toUpperCase()
    const q = query.get('q') ?? ''
    return page(db.news.filter((n) => (!symbol || n.symbols.includes(symbol)) && (!q || n.title.includes(q))), query)
  })

  // ── 管理後台：爬蟲 ──
  const jobOut = (j: (typeof db.jobs)[number]): CrawlerJob => ({
    ...j,
    next_run_at: j.enabled ? new Date(Date.now() + 3600_000).toISOString() : null,
    last_run: db.runs.filter((r) => r.job === j.name).sort((a, b) => String(b.started_at).localeCompare(String(a.started_at)))[0] ?? null,
  })
  router.on('GET', '/admin/crawlers', () => json(db.jobs.map(jobOut)))
  router.on('GET', '/admin/crawlers/runs', ({ query }) => {
    const job = query.get('job')
    const status = query.get('status')
    const rows = db.runs
      .filter((r) => (!job || r.job === job) && (!status || r.status === status))
      .sort((a, b) => String(b.started_at).localeCompare(String(a.started_at)))
    return page(rows, query)
  })
  router.on('PATCH', '/admin/crawlers/:name', ({ params, body }) => {
    const j = db.jobs.find((x) => x.name === params.name)
    if (!j) return error(404, `找不到工作 ${params.name}`)
    const patch = (body ?? {}) as Partial<CrawlerJob>
    if (patch.schedule !== undefined && patch.schedule.trim().split(/\s+/).length !== 5) return error(422, '排程格式錯誤：cron 需為 5 欄')
    Object.assign(j, patch)
    return json(jobOut(j))
  })
  router.on('POST', '/admin/crawlers/:name/run', ({ params }) => {
    const j = db.jobs.find((x) => x.name === params.name)
    if (!j) return error(404, `找不到工作 ${params.name}`)
    const now = new Date().toISOString()
    const skipped = j.name === 'news' && !j.config.feeds?.length
    const run = {
      id: `run_${++db.seq}`,
      job: j.name,
      status: skipped ? ('skipped' as const) : ('success' as const),
      trigger: 'manual' as const,
      rows: skipped ? 0 : 42,
      message: skipped ? '未設定新聞來源' : '（mock）執行完成',
      started_at: now,
      finished_at: now,
    }
    db.runs.push(run)
    return json(run, 202)
  })

  // ── 管理後台：外部推送來源 ──
  const sourceOut = ({ secret, ...s }: (typeof db.sources)[number]) => ({ ...s, secret_hint: `${secret.slice(0, 10)}…` })
  const newSecret = () => `whsec_${Math.random().toString(36).slice(2)}${Math.random().toString(36).slice(2)}`
  router.on('GET', '/admin/inbound-sources/types', () => json(db.inboundTypes))
  router.on('GET', '/admin/inbound-sources', ({ query }) => page(db.sources.map(sourceOut), query, 50))
  router.on('POST', '/admin/inbound-sources', ({ body }) => {
    const { name, allowed_types = [] } = (body ?? {}) as { name: string; allowed_types?: string[] }
    if (!/^[a-z0-9][a-z0-9_-]{1,99}$/.test(name ?? '')) return error(422, '名稱格式不符')
    if (db.sources.some((s) => s.name === name)) return error(409, '名稱已存在')
    const id = `src_${++db.seq}`
    const s = { id, name, endpoint: `/api/v1/webhooks/inbound/${id}`, allowed_types, is_active: true, secret: newSecret(), secret_hint: '', last_received_at: null, created_at: new Date().toISOString() }
    db.sources.push(s)
    return json({ ...sourceOut(s), secret: s.secret }, 201)
  })
  router.on('PATCH', '/admin/inbound-sources/:id', ({ params, body }) => {
    const s = db.sources.find((x) => x.id === params.id)
    if (!s) return error(404, '找不到推送來源')
    Object.assign(s, body)
    return json(sourceOut(s))
  })
  router.on('DELETE', '/admin/inbound-sources/:id', ({ params }) => {
    db.sources = db.sources.filter((x) => x.id !== params.id)
    return undefined
  })
  router.on('POST', '/admin/inbound-sources/:id/rotate-secret', ({ params }) => {
    const s = db.sources.find((x) => x.id === params.id)
    if (!s) return error(404, '找不到推送來源')
    s.secret = newSecret()
    return json({ ...sourceOut(s), secret: s.secret })
  })
  router.on('GET', '/admin/inbound-sources/:id/events', ({ params, query }) => page(db.events[params.id] ?? [], query, 50))

  // ── 管理：使用者 ──
  const adminUser = (u: (typeof db.users)[number]) => ({
    ...publicUser(u),
    email: u.email ?? null,
    is_active: u.is_active !== false,
    created_at: null,
    last_login_at: null,
    watchlist_count: db.watchlists[u.username]?.length ?? 0,
    webhook_count: db.webhooks.filter((h) => h.owner === u.username).length,
  })
  router.on('GET', '/admin/users', ({ query }) => {
    const q = query.get('q')?.toLowerCase()
    const items = db.users
      .filter((u) => !q || [u.username, u.name, u.email ?? ''].some((x) => x.toLowerCase().includes(q)))
      .filter((u) => !query.get('role') || u.role === query.get('role'))
      .filter((u) => !query.get('is_active') || String(u.is_active !== false) === query.get('is_active'))
    return page(items.map(adminUser), query)
  })
  router.on('PATCH', '/admin/users/:id', ({ headers, params, body }) => {
    const u = db.users.find((x) => x.id === params.id)
    if (!u) return error(404, '找不到使用者')
    const patch = (body ?? {}) as { role?: typeof u.role; is_active?: boolean; name?: string }
    const self = currentUser(headers)?.id === u.id
    if (self && ((patch.role && patch.role !== 'admin') || patch.is_active === false)) return error(409, '不能停用或降級自己的帳號')
    Object.assign(u, patch)
    return json(adminUser(u))
  })
  router.on('POST', '/admin/users/:id/reset-password', ({ headers, params, body }) => {
    const u = db.users.find((x) => x.id === params.id)
    if (!u) return error(404, '找不到使用者')
    if (currentUser(headers)?.id === u.id) return error(409, '自己的密碼請到設定頁變更')
    const chosen = (body as { new_password?: string } | undefined)?.new_password
    u.password = chosen ?? `tmp-${Math.random().toString(36).slice(2, 12)}`
    return json({ temporary_password: chosen ? null : u.password })
  })

  // ── 會員：自選股 ──
  const me = (headers: Headers) => currentUser(headers)!.username
  const watchOut = (username: string) =>
    (db.watchlists[username] ?? []).map((symbol, i) => {
      const s = stockOf(symbol)!
      const p = db.prices[symbol]?.at(-1)
      return {
        symbol, market: s.market, name: s.name, short_name: s.short_name, kind: s.kind, sort_order: i, added_at: null,
        trade_date: p?.trade_date ?? null, close: p?.close ?? null, change: p?.change ?? null, change_percent: p ? pct(p.change, p.close) : null,
      }
    })
  router.on('GET', '/me/watchlist', ({ headers }) => json(watchOut(me(headers))))
  router.on('PUT', '/me/watchlist/:symbol', ({ headers, params }) => {
    const s = stockOf(params.symbol)
    if (!s) return error(404, `找不到股票 ${params.symbol.toUpperCase()}`)
    const list = (db.watchlists[me(headers)] ??= [])
    if (!list.includes(s.symbol)) {
      if (list.length >= 100) return error(409, '自選股最多 100 檔')
      list.push(s.symbol)
    }
    return json(watchOut(me(headers)))
  })
  router.on('DELETE', '/me/watchlist/:symbol', ({ headers, params }) => {
    const u = me(headers)
    db.watchlists[u] = (db.watchlists[u] ?? []).filter((x) => x !== params.symbol.toUpperCase())
    return json(watchOut(u))
  })
  router.on('PUT', '/me/watchlist', ({ headers, body }) => {
    const u = me(headers)
    const current = db.watchlists[u] ?? []
    const wanted = [...new Set(((body as { symbols?: string[] })?.symbols ?? []).map((x) => x.toUpperCase()))].filter((x) => current.includes(x))
    db.watchlists[u] = [...wanted, ...current.filter((x) => !wanted.includes(x))]
    return json(watchOut(u))
  })

  // ── 會員：追蹤通知 webhook ──
  const hookOut = ({ owner: _o, secret, ...h }: (typeof db.webhooks)[number]) => ({ ...h, secret_hint: `${secret.slice(0, 10)}…` })
  const ownHook = (headers: Headers, id: string) => db.webhooks.find((h) => h.id === id && h.owner === me(headers))
  const badEvents = (events: string[]) => events.filter((e) => !db.webhookEvents.some((x) => x.event === e))
  router.on('GET', '/me/webhooks/events', () => json(db.webhookEvents))
  router.on('GET', '/me/webhooks', ({ headers }) => json(db.webhooks.filter((h) => h.owner === me(headers)).map(hookOut)))
  router.on('POST', '/me/webhooks', ({ headers, body }) => {
    const { url = '', name = '', events = [] } = (body ?? {}) as { url?: string; name?: string; events?: string[] }
    if (!url.startsWith('https://')) return error(422, '網址必須是 https://')
    if (/^https:\/\/(localhost|127\.|10\.|192\.168\.)/.test(url)) return error(422, '不可使用本機或內網網址')
    if (badEvents(events).length) return error(422, `未知事件：${badEvents(events).join(', ')}`)
    if (db.webhooks.filter((h) => h.owner === me(headers)).length >= 5) return error(409, '每位會員最多 5 個 webhook')
    const h = {
      id: `whk_${++db.seq}`, owner: me(headers), secret: newSecret(), name, url, events: [...new Set(events)].sort(), is_active: true,
      disabled_reason: null, secret_hint: '', consecutive_failures: 0, last_success_at: null, last_failure_at: null, created_at: new Date().toISOString(),
    }
    db.webhooks.push(h)
    return json({ ...hookOut(h), secret: h.secret }, 201)
  })
  router.on('PATCH', '/me/webhooks/:id', ({ headers, params, body }) => {
    const h = ownHook(headers, params.id)
    if (!h) return error(404, '找不到 webhook')
    const patch = (body ?? {}) as Partial<Webhook>
    if (patch.events && badEvents(patch.events).length) return error(422, `未知事件：${badEvents(patch.events).join(', ')}`)
    Object.assign(h, patch)
    if (patch.is_active) Object.assign(h, { disabled_reason: null, consecutive_failures: 0 })
    return json(hookOut(h))
  })
  router.on('DELETE', '/me/webhooks/:id', ({ headers, params }) => {
    const h = ownHook(headers, params.id)
    if (!h) return error(404, '找不到 webhook')
    db.webhooks.splice(db.webhooks.indexOf(h), 1)
    return { status: 204 }
  })
  router.on('POST', '/me/webhooks/:id/rotate-secret', ({ headers, params }) => {
    const h = ownHook(headers, params.id)
    if (!h) return error(404, '找不到 webhook')
    h.secret = newSecret()
    return json({ ...hookOut(h), secret: h.secret })
  })
  router.on('POST', '/me/webhooks/:id/test', ({ headers, params }) => {
    const h = ownHook(headers, params.id)
    if (!h) return error(404, '找不到 webhook')
    const now = new Date().toISOString()
    // mock 不會真的送出：網址含 fail 時模擬失敗
    const ok = !h.url.includes('fail')
    const d: Delivery = {
      id: `dlv_${++db.seq}`, event: 'ping', status: ok ? 'success' : 'failed', attempts: 1, response_status: ok ? 200 : 500,
      error: ok ? null : 'HTTP 500', duration_ms: 42, next_attempt_at: now, created_at: now, delivered_at: ok ? now : null,
    }
    ;(db.deliveries[h.id] ??= []).unshift(d)
    return json(d)
  })
  router.on('GET', '/me/webhooks/:id/deliveries', ({ headers, params, query }) =>
    ownHook(headers, params.id) ? page(db.deliveries[params.id] ?? [], query, 50) : error(404, '找不到 webhook'),
  )

  return async (input, init) => {
    const url = new URL(input, 'http://mock.local')
    const path = url.pathname.replace(/^.*?\/api\/v\d+/, '') || '/'
    const headers = new Headers(init.headers)
    const body = typeof init.body === 'string' ? JSON.parse(init.body) : undefined

    await new Promise<void>((resolve, reject) => {
      const t = setTimeout(resolve, latencyMs)
      init.signal?.addEventListener('abort', () => (clearTimeout(t), reject(init.signal!.reason)))
    })
    const method = (init.method ?? 'GET').toUpperCase()
    const respond = (status: number, detail: string) =>
      new Response(JSON.stringify({ detail }), { status, headers: { 'content-type': 'application/json' } })
    const user = currentUser(headers)
    // 管理端點：需 admin；登入端點、公開的 GET 以外都需登入（/auth/me 由 handler 自行回 401）
    if (path.startsWith('/admin/')) {
      if (!user) return respond(401, '未登入或登入已過期')
      if (user.role !== 'admin') return respond(403, '沒有權限')
    }
    // /me/* 一律需登入（GET 也是）
    const isPublic = path.startsWith('/auth/') || (publicRead && method === 'GET' && !path.startsWith('/me/'))
    if (!isPublic && !user) return respond(401, '未登入或登入已過期')
    const res = await router.handle(method, path, url.searchParams, body, headers)
    const status = res?.status ?? 200
    return new Response(status === 204 || res?.body === undefined ? null : JSON.stringify(res.body), {
      status,
      headers: { 'content-type': 'application/json' },
    })
  }
}
