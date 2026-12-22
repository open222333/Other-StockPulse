import { ArrowDown, ArrowUp, Bell, Trash2 } from 'lucide-react'
import { Link } from 'react-router'

import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { Change } from '@/components/market/change'
import { StockLink } from '@/components/market/stock-link'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { useRemoveWatch, useReorderWatch, useWatchlist } from '@/features/member/api'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { formatPrice, formatTradeDate } from '@/lib/format'

export function WatchlistPage() {
  useDocumentTitle('自選股')
  const list = useWatchlist()
  const remove = useRemoveWatch()
  const reorder = useReorderWatch()
  const items = list.data ?? []

  const move = (index: number, delta: number) => {
    const symbols = items.map((i) => i.symbol)
    const [s] = symbols.splice(index, 1)
    symbols.splice(index + delta, 0, s)
    reorder.mutate(symbols)
  }

  return (
    <>
      <PageHeader
        title="自選股"
        description="追蹤的股票有新公告、新聞、法人資料或除權息時，可透過追蹤通知推送給你"
        actions={
          <Button variant="outline" asChild>
            <Link to="/notifications">
              <Bell /> 追蹤通知設定
            </Link>
          </Button>
        }
      />
      <Card className="py-0">
        {list.isLoading ? (
          <Skeleton className="h-40 w-full rounded-xl" />
        ) : list.error ? (
          <ErrorState error={list.error} onRetry={() => list.refetch()} />
        ) : !items.length ? (
          <EmptyState
            title="還沒有自選股"
            description="在個股頁按「加入自選股」"
            action={
              <Button variant="outline" asChild>
                <Link to="/stocks">搜尋股票</Link>
              </Button>
            }
          />
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>股票</TableHead>
                <TableHead className="text-right">收盤</TableHead>
                <TableHead className="text-right">漲跌</TableHead>
                <TableHead className="hidden sm:table-cell">交易日</TableHead>
                <TableHead className="w-32 text-right">
                  <span className="sr-only">操作</span>
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {items.map((i, idx) => (
                <TableRow key={i.symbol}>
                  <TableCell>
                    <StockLink symbol={i.symbol} name={i.short_name} market={i.market} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{formatPrice(i.close)}</TableCell>
                  <TableCell className="text-right">
                    <Change value={i.change} percent={i.change_percent} />
                  </TableCell>
                  <TableCell className="text-muted-foreground hidden text-xs sm:table-cell">{formatTradeDate(i.trade_date, false)}</TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end gap-1">
                      <Button variant="ghost" size="icon-sm" aria-label={`${i.symbol} 上移`} disabled={idx === 0 || reorder.isPending} onClick={() => move(idx, -1)}>
                        <ArrowUp />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon-sm"
                        aria-label={`${i.symbol} 下移`}
                        disabled={idx === items.length - 1 || reorder.isPending}
                        onClick={() => move(idx, 1)}
                      >
                        <ArrowDown />
                      </Button>
                      <Button variant="ghost" size="icon-sm" aria-label={`移除 ${i.symbol}`} disabled={remove.isPending} onClick={() => remove.mutate(i.symbol)}>
                        <Trash2 />
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Card>
    </>
  )
}
