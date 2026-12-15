import type { ColumnDef } from '@tanstack/react-table'
import { useNavigate } from 'react-router'

import { PageHeader } from '@/components/common/page-header'
import { SearchBox } from '@/components/common/search-box'
import { DataTable } from '@/components/data-table/data-table'
import { StockLink } from '@/components/market/stock-link'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useStocks } from '@/features/market/api'
import { MARKET_LABELS, type Stock } from '@/features/market/types'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { useListParams } from '@/hooks/use-list-params'
import { formatTradeDate } from '@/lib/format'

const columns: ColumnDef<Stock>[] = [
  { id: 'symbol', header: '股票', cell: ({ row }) => <StockLink symbol={row.original.symbol} name={row.original.short_name} /> },
  { id: 'market', header: '市場', cell: ({ row }) => MARKET_LABELS[row.original.market] },
  { id: 'name', header: '名稱', cell: ({ row }) => <span className="text-muted-foreground">{row.original.name}</span> },
  { id: 'industry', header: '產業', cell: ({ row }) => (row.original.kind === 'etf' ? 'ETF / ETN' : (row.original.industry ?? '—')) },
  { id: 'listed_date', header: '上市櫃日', cell: ({ row }) => formatTradeDate(row.original.listed_date, false) },
]

const ALL = 'all'

export function StocksPage() {
  useDocumentTitle('股票')
  const navigate = useNavigate()
  const { params, update } = useListParams({ pageSize: 20, filters: ['market', 'kind'] })
  const query = { q: params.q, market: params.market as string, kind: params.kind as string, page: params.page, page_size: params.pageSize }
  const stocks = useStocks(query)

  return (
    <>
      <PageHeader title="股票" description="上市、上櫃股票與 ETF；點選進入個股頁" />
      <DataTable
        tableId="stocks"
        columns={columns}
        data={stocks.data?.items}
        total={stocks.data?.total ?? 0}
        params={params}
        onParamsChange={update}
        getRowId={(s) => s.symbol}
        isLoading={stocks.isLoading}
        isFetching={stocks.isFetching}
        error={stocks.error}
        onRetry={() => stocks.refetch()}
        onRowClick={(s) => navigate(`/stocks/${s.symbol}`)}
        toolbar={() => (
          <>
            <SearchBox value={params.q ?? ''} onChange={(q) => update({ q })} placeholder="代號或名稱，例如 2330、台積" label="搜尋股票" />
            <Select value={(params.market as string) ?? ALL} onValueChange={(v) => update({ market: v === ALL ? undefined : v })}>
              <SelectTrigger className="w-28" aria-label="市場">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>全部市場</SelectItem>
                <SelectItem value="TWSE">上市</SelectItem>
                <SelectItem value="TPEX">上櫃</SelectItem>
              </SelectContent>
            </Select>
            <Select value={(params.kind as string) ?? ALL} onValueChange={(v) => update({ kind: v === ALL ? undefined : v })}>
              <SelectTrigger className="w-32" aria-label="類型">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>股票與 ETF</SelectItem>
                <SelectItem value="stock">股票</SelectItem>
                <SelectItem value="etf">ETF / ETN</SelectItem>
              </SelectContent>
            </Select>
          </>
        )}
      />
    </>
  )
}
