import { useState, type ReactNode } from 'react'
import { ExternalLink } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { Area, AreaChart, CartesianGrid, Tooltip, XAxis, YAxis } from 'recharts'

import { ChartCard, ChartTooltipContent } from '@/components/charts/chart'
import { axisProps, gridProps, lineCursor, SERIES } from '@/components/charts/theme'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState, PageLoader } from '@/components/common/states'
import { Change, Signed } from '@/components/market/change'
import { WatchButton } from '@/components/market/watch-button'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { ApiError } from '@/api/client'
import { useAnnouncements, useCorporateActions, useInstitutional, useNews, useStock, useStockPrices } from '@/features/market/api'
import { ACTION_LABELS, MARKET_LABELS } from '@/features/market/types'
import { useDocumentTitle } from '@/hooks/use-document-title'
import {
  addDays,
  formatAmount,
  formatDateTime,
  formatLots,
  formatNetLots,
  formatPrice,
  formatRatio,
  formatTradeDate,
  taipeiToday,
} from '@/lib/format'

const RANGES = [
  { label: '1 個月', days: 31 },
  { label: '3 個月', days: 92 },
  { label: '6 個月', days: 183 },
  { label: '1 年', days: 366 },
  { label: '3 年', days: 1096 },
]

function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-muted-foreground text-xs">{label}</span>
      <span className="font-medium tabular-nums">{value}</span>
    </div>
  )
}

export function StockDetailPage() {
  const symbol = (useParams().symbol ?? '').toUpperCase()
  const [days, setDays] = useState(183)
  const end = taipeiToday()
  const start = addDays(end, -days)
  const stock = useStock(symbol)
  const prices = useStockPrices(symbol, start, end)
  const actions = useCorporateActions({ symbol, start: addDays(end, -3 * 365), end: addDays(end, 180), page_size: 50 })
  const inst = useInstitutional({ symbol, page_size: 10 })
  const announcements = useAnnouncements({ symbol, page_size: 10 })
  const news = useNews({ symbol, page_size: 10 })
  const s = stock.data
  useDocumentTitle(s ? `${s.symbol} ${s.short_name}` : symbol)

  if (stock.isLoading) return <PageLoader />
  if (stock.error) {
    const notFound = stock.error instanceof ApiError && stock.error.status === 404
    return (
      <Card>
        {notFound ? (
          <EmptyState
            title={`找不到股票 ${symbol}`}
            description="代號可能有誤，或尚未匯入股票主檔"
            action={
              <Button variant="outline" asChild>
                <Link to="/stocks">搜尋股票</Link>
              </Button>
            }
          />
        ) : (
          <ErrorState error={stock.error} onRetry={() => stock.refetch()} />
        )}
      </Card>
    )
  }
  if (!s) return null

  const items = prices.data?.items ?? []
  const latest = [...items].reverse().find((p) => p.close !== null)
  const chartData = items.filter((p) => p.close !== null).map((p) => ({ date: p.trade_date, close: Number(p.close) }))
  const prevClose = latest?.close && latest.change ? Number(latest.close) - Number(latest.change) : null
  const pct = latest?.change && prevClose ? ((Number(latest.change) / prevClose) * 100).toFixed(2) : null

  return (
    <>
      <PageHeader
        title={`${s.symbol} ${s.short_name}`}
        description={[s.name, MARKET_LABELS[s.market], s.kind === 'etf' ? 'ETF / ETN' : s.industry].filter(Boolean).join(' · ')}
        actions={
          <>
            {!s.is_active && <Badge variant="secondary">已下市 / 停止交易</Badge>}
            <WatchButton symbol={s.symbol} />
          </>
        }
      />

      <Card>
        <CardContent className="flex flex-wrap items-end gap-x-10 gap-y-4">
          {prices.isLoading ? (
            <Skeleton className="h-12 w-full" />
          ) : latest ? (
            <>
              <div className="flex flex-col">
                <span className="text-muted-foreground text-xs">收盤（{formatTradeDate(latest.trade_date)}）</span>
                <span className="text-3xl font-semibold tabular-nums">{formatPrice(latest.close)}</span>
              </div>
              <Stat label="漲跌" value={<Change value={latest.change} percent={pct} />} />
              <Stat label="開盤" value={formatPrice(latest.open)} />
              <Stat label="最高" value={formatPrice(latest.high)} />
              <Stat label="最低" value={formatPrice(latest.low)} />
              <Stat label="成交量" value={formatLots(latest.volume)} />
              <Stat label="成交金額" value={formatAmount(latest.turnover)} />
            </>
          ) : (
            <p className="text-muted-foreground text-sm">此區間沒有收盤資料（收盤價從開始排程匯入那天起累積）</p>
          )}
        </CardContent>
      </Card>

      <ChartCard
        title="收盤價走勢"
        description="未還原除權息"
        isLoading={prices.isLoading}
        error={prices.error}
        onRetry={() => prices.refetch()}
        height={280}
        action={
          <div className="flex rounded-md border p-0.5" role="group" aria-label="期間">
            {RANGES.map((r) => (
              <Button
                key={r.days}
                size="sm"
                variant={days === r.days ? 'secondary' : 'ghost'}
                className="h-7 px-2 text-xs"
                aria-pressed={days === r.days}
                onClick={() => setDays(r.days)}
              >
                {r.label}
              </Button>
            ))}
          </div>
        }
        table={{
          columns: [
            { key: 'date', label: '日期' },
            { key: 'close', label: '收盤', numeric: true },
          ],
          rows: [...chartData].reverse().map((d) => ({ date: formatTradeDate(d.date), close: formatPrice(d.close) })),
        }}
      >
        {chartData.length === 0 ? (
          <EmptyState title="此區間沒有資料" />
        ) : (
          <AreaChart data={chartData} margin={{ left: 0, right: 8, top: 8 }}>
            <defs>
              <linearGradient id="close-fill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor={SERIES[0]} stopOpacity={0.25} />
                <stop offset="100%" stopColor={SERIES[0]} stopOpacity={0} />
              </linearGradient>
            </defs>
            <CartesianGrid {...gridProps} />
            <XAxis dataKey="date" {...axisProps} tickFormatter={(d: string) => d.slice(5).replace('-', '/')} minTickGap={24} />
            <YAxis {...axisProps} domain={['auto', 'auto']} width={56} tickFormatter={(v: number) => formatPrice(v, v >= 100 ? 0 : 2)} />
            <Tooltip
              cursor={lineCursor}
              content={
                <ChartTooltipContent
                  names={{ close: '收盤' }}
                  labelFormatter={(l) => formatTradeDate(String(l))}
                  valueFormatter={(v) => formatPrice(v)}
                />
              }
            />
            <Area type="monotone" dataKey="close" stroke={SERIES[0]} strokeWidth={2} fill="url(#close-fill)" isAnimationActive={false} />
          </AreaChart>
        )}
      </ChartCard>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="gap-3">
          <CardHeader>
            <CardTitle className="text-base">除權息 / 公司行動</CardTitle>
          </CardHeader>
          <CardContent>
            {actions.isLoading ? (
              <Skeleton className="h-32 w-full" />
            ) : !actions.data?.items.length ? (
              <EmptyState title="近三年沒有紀錄" />
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>日期</TableHead>
                    <TableHead>類型</TableHead>
                    <TableHead className="text-right">現金股利</TableHead>
                    <TableHead className="text-right">配股 / 比例</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {[...actions.data.items].reverse().map((a) => (
                    <TableRow key={a.id}>
                      <TableCell className="tabular-nums">{formatTradeDate(a.ex_date)}</TableCell>
                      <TableCell>{a.note || ACTION_LABELS[a.action_type]}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatRatio(a.cash_dividend)}</TableCell>
                      <TableCell className="text-right tabular-nums">{formatRatio(a.stock_dividend_ratio ?? a.ratio)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card className="gap-3">
          <CardHeader>
            <CardTitle className="text-base">三大法人買賣超（張）</CardTitle>
          </CardHeader>
          <CardContent>
            {inst.isLoading ? (
              <Skeleton className="h-32 w-full" />
            ) : !inst.data?.items.length ? (
              <EmptyState title="尚無資料" />
            ) : (
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>日期</TableHead>
                    <TableHead className="text-right">外資</TableHead>
                    <TableHead className="text-right">投信</TableHead>
                    <TableHead className="text-right">自營商</TableHead>
                    <TableHead className="text-right">合計</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {inst.data.items.map((r) => (
                    <TableRow key={r.trade_date}>
                      <TableCell className="tabular-nums">{formatTradeDate(r.trade_date, false)}</TableCell>
                      {([r.foreign_net, r.trust_net, r.dealer_net, r.total_net] as const).map((v, i) => (
                        <TableCell key={i} className="text-right">
                          <Signed value={v}>{formatNetLots(v)}</Signed>
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </CardContent>
        </Card>

        <Card className="gap-3">
          <CardHeader>
            <CardTitle className="text-base">重大訊息</CardTitle>
          </CardHeader>
          <CardContent>
            {announcements.isLoading ? (
              <Skeleton className="h-32 w-full" />
            ) : !announcements.data?.items.length ? (
              <EmptyState title="尚無公告" />
            ) : (
              <ul className="flex flex-col gap-3 text-sm">
                {announcements.data.items.map((a) => (
                  <li key={a.id}>
                    <details>
                      <summary className="cursor-pointer">{a.title}</summary>
                      {a.content && <p className="text-muted-foreground mt-1 text-xs whitespace-pre-line">{a.content}</p>}
                    </details>
                    <div className="text-muted-foreground text-xs">{formatDateTime(a.published_at)}</div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="gap-3">
          <CardHeader>
            <CardTitle className="text-base">相關新聞</CardTitle>
          </CardHeader>
          <CardContent>
            {news.isLoading ? (
              <Skeleton className="h-32 w-full" />
            ) : !news.data?.items.length ? (
              <EmptyState title="尚無新聞" />
            ) : (
              <ul className="flex flex-col gap-3 text-sm">
                {news.data.items.map((n) => (
                  <li key={n.id}>
                    <a href={n.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-start gap-1 hover:underline">
                      {n.title} <ExternalLink className="mt-0.5 size-3 shrink-0" />
                    </a>
                    <div className="text-muted-foreground text-xs">
                      {n.source} · {formatDateTime(n.published_at)}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </>
  )
}
