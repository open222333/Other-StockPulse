import { ExternalLink } from 'lucide-react'
import type { ReactNode } from 'react'

import { PageHeader } from '@/components/common/page-header'
import { SearchBox } from '@/components/common/search-box'
import { EmptyState, ErrorState } from '@/components/common/states'
import { DataTablePagination } from '@/components/data-table/pagination'
import { StockLink } from '@/components/market/stock-link'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'
import { useAnnouncements, useNews } from '@/features/market/api'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { useListParams } from '@/hooks/use-list-params'
import { formatDateTime } from '@/lib/format'

function ListShell({ isLoading, error, onRetry, empty, children }: {
  isLoading: boolean
  error: unknown
  onRetry: () => void
  empty: boolean
  children: ReactNode
}) {
  return (
    <Card>
      <CardContent>
        {isLoading ? (
          <Skeleton className="h-64 w-full" />
        ) : error ? (
          <ErrorState error={error} onRetry={onRetry} />
        ) : empty ? (
          <EmptyState description="試著調整搜尋條件，或等待下一次排程更新" />
        ) : (
          children
        )}
      </CardContent>
    </Card>
  )
}

export function NewsPage() {
  useDocumentTitle('新聞')
  const { params, update } = useListParams({ pageSize: 20, filters: ['symbol'] })
  const news = useNews({ q: params.q, symbol: params.symbol as string, page: params.page, page_size: params.pageSize })
  return (
    <>
      <PageHeader title="新聞" description="多來源新聞標題與摘要；點標題到原文閱讀" actions={
        <SearchBox value={params.q ?? ''} onChange={(q) => update({ q })} placeholder="搜尋標題" />
      } />
      <ListShell isLoading={news.isLoading} error={news.error} onRetry={() => news.refetch()} empty={!news.data?.items.length}>
        <ul className="divide-y">
          {news.data?.items.map((n) => (
            <li key={n.id} className="flex flex-col gap-1 py-3">
              <a href={n.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-start gap-1 font-medium hover:underline">
                {n.title} <ExternalLink className="mt-1 size-3 shrink-0" />
              </a>
              {n.summary && <p className="text-muted-foreground text-sm">{n.summary}</p>}
              <div className="text-muted-foreground flex flex-wrap items-center gap-2 text-xs">
                <span>{n.source}</span>
                <span>{formatDateTime(n.published_at)}</span>
                {n.symbols.map((s) => (
                  <StockLink key={s} symbol={s} />
                ))}
              </div>
            </li>
          ))}
        </ul>
      </ListShell>
      <DataTablePagination page={params.page ?? 1} pageSize={params.pageSize ?? 20} total={news.data?.total ?? 0} onChange={update} />
    </>
  )
}

export function AnnouncementsPage() {
  useDocumentTitle('重大訊息')
  const { params, update } = useListParams({ pageSize: 20, filters: ['symbol'] })
  const list = useAnnouncements({ q: params.q, symbol: params.symbol as string, page: params.page, page_size: params.pageSize })
  return (
    <>
      <PageHeader title="重大訊息" description="上市、上櫃公司重大訊息（公開資訊觀測站）" actions={
        <SearchBox value={params.q ?? ''} onChange={(q) => update({ q })} placeholder="搜尋主旨或公司" />
      } />
      <ListShell isLoading={list.isLoading} error={list.error} onRetry={() => list.refetch()} empty={!list.data?.items.length}>
        <ul className="divide-y">
          {list.data?.items.map((a) => (
            <li key={a.id} className="flex flex-col gap-1 py-3">
              <div className="flex flex-wrap items-center gap-2 text-sm">
                {a.symbol && <StockLink symbol={a.symbol} name={a.company_name} />}
                <span className="text-muted-foreground text-xs">{formatDateTime(a.published_at)}</span>
                {a.clause && <span className="text-muted-foreground text-xs">{a.clause}</span>}
              </div>
              <details>
                <summary className="cursor-pointer font-medium">{a.title}</summary>
                {a.content && <p className="text-muted-foreground mt-1 text-sm whitespace-pre-line">{a.content}</p>}
              </details>
            </li>
          ))}
        </ul>
      </ListShell>
      <DataTablePagination page={params.page ?? 1} pageSize={params.pageSize ?? 20} total={list.data?.total ?? 0} onChange={update} />
    </>
  )
}
