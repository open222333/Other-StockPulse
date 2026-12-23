import { describe, expect, it } from 'vitest'

import { createMockTransport } from '@/api/mock'

const call = async (t: ReturnType<typeof createMockTransport>, method: string, url: string, body?: unknown, token = 'mock-token:admin') => {
  const res = await t(url, {
    method,
    headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : undefined,
  })
  return { status: res.status, body: res.status === 204 ? null : await res.json() }
}

describe('mock api', () => {
  const t = createMockTransport({ latencyMs: 0 })

  it('allows public reads, requires login for writes and admin for /admin', async () => {
    expect((await call(t, 'GET', '/api/v1/stocks', undefined, '')).status).toBe(200)
    expect((await call(t, 'GET', '/api/v1/admin/crawlers', undefined, '')).status).toBe(401)
    expect((await call(t, 'GET', '/api/v1/admin/crawlers', undefined, 'mock-token:viewer')).status).toBe(403)
    expect((await call(t, 'GET', '/api/v1/admin/crawlers')).status).toBe(200)
    const closed = createMockTransport({ latencyMs: 0, publicRead: false })
    expect((await call(closed, 'GET', '/api/v1/stocks', undefined, '')).status).toBe(401)
  })

  it('matches backend formats: strings for prices, paginated lists', async () => {
    const list = await call(t, 'GET', '/api/v1/stocks?q=台積&page_size=2')
    expect(list.body).toMatchObject({ page: 1, page_size: 2 })
    expect(list.body.items[0].symbol).toBe('2330')
    const prices = await call(t, 'GET', '/api/v1/stocks/2330/prices')
    const p = prices.body.items.at(-1)
    expect(typeof p.close).toBe('string')
    expect(typeof p.volume).toBe('number')
    expect(p.trade_date).toMatch(/^\d{4}-\d{2}-\d{2}$/)
    const batch = await call(t, 'GET', '/api/v1/prices?symbols=TWSE:2330,TPEX:6488,9999')
    expect(batch.body.missing).toEqual(['9999'])
    expect(batch.body.stocks.map((s: { symbol: string }) => s.symbol)).toEqual(['2330', '6488'])
    expect((await call(t, 'GET', '/api/v1/stocks/9999')).status).toBe(404)
  })

  it('registers members and rejects duplicates', async () => {
    const r = await call(t, 'POST', '/api/v1/auth/register', { username: 'member1', password: 'password-1' }, '')
    expect(r.status).toBe(201)
    expect(r.body.user.role).toBe('viewer')
    expect((await call(t, 'POST', '/api/v1/auth/register', { username: 'member1', password: 'password-1' }, '')).status).toBe(409)
  })

  it('runs crawlers and manages inbound sources', async () => {
    const run = await call(t, 'POST', '/api/v1/admin/crawlers/prices/run')
    expect(run.status).toBe(202)
    const runs = await call(t, 'GET', '/api/v1/admin/crawlers/runs?job=prices')
    expect(runs.body.items[0].id).toBe(run.body.id)
    expect((await call(t, 'PATCH', '/api/v1/admin/crawlers/prices', { schedule: 'bad' })).status).toBe(422)
    const created = await call(t, 'POST', '/api/v1/admin/inbound-sources', { name: 'feed-a' })
    expect(created.body.secret).toMatch(/^whsec_/)
    const listed = await call(t, 'GET', '/api/v1/admin/inbound-sources')
    expect(listed.body.total).toBe(1)
    expect(listed.body.items[0]).not.toHaveProperty('secret')
    expect((await call(t, 'POST', '/api/v1/admin/inbound-sources', { name: 'feed-a' })).status).toBe(409)
    expect((await call(t, 'DELETE', `/api/v1/admin/inbound-sources/${created.body.id}`)).status).toBe(204)
  })
})
