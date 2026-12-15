import { Link } from 'react-router'

import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { Change } from '@/components/market/change'
import { StockLink } from '@/components/market/stock-link'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useAnnouncements, useMarketOverview, useNews } from '@/features/market/api'
import { MARKET_LABELS, type Mover } from '@/features/market/types'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { formatAmount, formatDateTime, formatLots, formatNumber, formatPrice, formatTradeDate } from '@/lib/format'

/** 漲跌幅排行顯示漲跌；成交量排行顯示成交量（三欄並排時避免擠壓） */
function MoverTable({ title, rows, loading, metric = 'change' }: { title: string; rows: Mover[] | undefined; loading: boolean; metric?: 'change' | 'volume' }) {
  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="text-base">{title}</CardTitle>
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-48 w-full" />
        ) : !rows?.length ? (
          <EmptyState title="尚無資料" />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>股票</TableHead>
                <TableHead className="text-right">收盤</TableHead>
                <TableHead className="text-right">{metric === 'change' ? '漲跌幅' : '成交量'}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((m) => (
                <TableRow key={m.symbol}>
                  <TableCell>
                    <StockLink symbol={m.symbol} name={m.name} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{formatPrice(m.close)}</TableCell>
                  <TableCell className="text-right">
                    {metric === 'change' ? <Change value={m.change} percent={m.change_percent} percentOnly /> : <span className="tabular-nums">{formatLots(m.volume)}</span>}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
    </Card>
  )
}

export function MarketPage() {
  useDocumentTitle('市場動態')
  const overview = useMarketOverview()
  const news = useNews({ page_size: 6 })
  const announcements = useAnnouncements({ page_size: 6 })
  const data = overview.data

  return (
    <>
      <PageHeader
        title="市場動態"
        description={data?.trade_date ? `最近交易日 ${formatTradeDate(data.trade_date)}` : '上市、上櫃每日收盤資訊'}
      />

      {overview.error ? (
        <Card>
          <ErrorState error={overview.error} onRetry={() => overview.refetch()} />
        </Card>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {overview.isLoading
            ? [0, 1].map((i) => <Skeleton key={i} className="h-28 w-full rounded-xl" />)
            : data?.markets.map((m) => (
                <Card key={m.market} className="gap-2">
                  <CardHeader>
                    <CardDescription>
                      {MARKET_LABELS[m.market]}成交金額{m.trade_date && `（${formatTradeDate(m.trade_date, false)}）`}
                    </CardDescription>
                    <CardTitle className="text-2xl tabular-nums">{formatAmount(m.turnover)}</CardTitle>
                  </CardHeader>
                  <CardContent className="text-muted-foreground flex gap-4 text-sm">
                    <span>
                      上漲 <span className="text-red-600 tabular-nums dark:text-red-400">{formatNumber(m.up)}</span>
                    </span>
                    <span>
                      下跌 <span className="text-green-600 tabular-nums dark:text-green-400">{formatNumber(m.down)}</span>
                    </span>
                    <span>持平 {formatNumber(m.unchanged)}</span>
                  </CardContent>
                </Card>
              ))}
        </div>
      )}

      <div className="grid gap-4 xl:grid-cols-3">
        <MoverTable title="漲幅排行" rows={data?.gainers} loading={overview.isLoading} />
        <MoverTable title="跌幅排行" rows={data?.losers} loading={overview.isLoading} />
        <MoverTable title="成交量排行" rows={data?.most_active} loading={overview.isLoading} metric="volume" />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <Card className="gap-3">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">最新新聞</CardTitle>
            <Link to="/news" className="text-muted-foreground hover:text-foreground text-sm">
              更多
            </Link>
          </CardHeader>
          <CardContent>
            {news.isLoading ? (
              <Skeleton className="h-40 w-full" />
            ) : !news.data?.items.length ? (
              <EmptyState title="尚無新聞" />
            ) : (
              <ul className="flex flex-col gap-3">
                {news.data.items.map((n) => (
                  <li key={n.id} className="text-sm">
                    <a href={n.url} target="_blank" rel="noopener noreferrer" className="hover:underline">
                      {n.title}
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
        <Card className="gap-3">
          <CardHeader className="flex flex-row items-center justify-between">
            <CardTitle className="text-base">最新重大訊息</CardTitle>
            <Link to="/announcements" className="text-muted-foreground hover:text-foreground text-sm">
              更多
            </Link>
          </CardHeader>
          <CardContent>
            {announcements.isLoading ? (
              <Skeleton className="h-40 w-full" />
            ) : !announcements.data?.items.length ? (
              <EmptyState title="尚無公告" />
            ) : (
              <ul className="flex flex-col gap-3">
                {announcements.data.items.map((a) => (
                  <li key={a.id} className="text-sm">
                    {a.symbol && <StockLink symbol={a.symbol} name={a.company_name} />} {a.title}
                    <div className="text-muted-foreground text-xs">{formatDateTime(a.published_at)}</div>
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
