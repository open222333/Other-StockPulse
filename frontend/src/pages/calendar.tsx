import type { ColumnDef } from '@tanstack/react-table'

import { PageHeader } from '@/components/common/page-header'
import { DataTable } from '@/components/data-table/data-table'
import { StockLink } from '@/components/market/stock-link'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useCorporateActions } from '@/features/market/api'
import { ACTION_LABELS, type CorporateAction, type CorporateActionType } from '@/features/market/types'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { useListParams } from '@/hooks/use-list-params'
import { addDays, formatRatio, formatTradeDate, taipeiToday } from '@/lib/format'

const columns: ColumnDef<CorporateAction>[] = [
  { id: 'ex_date', header: '日期', cell: ({ row }) => <span className="tabular-nums">{formatTradeDate(row.original.ex_date)}</span> },
  {
    id: 'symbol',
    header: '股票',
    cell: ({ row }) => <StockLink symbol={row.original.symbol} name={row.original.name} market={row.original.market} />,
  },
  { id: 'type', header: '類型', cell: ({ row }) => row.original.note || ACTION_LABELS[row.original.action_type] },
  {
    id: 'cash',
    header: () => <div className="text-right">現金股利（元）</div>,
    cell: ({ row }) => <div className="text-right tabular-nums">{formatRatio(row.original.cash_dividend)}</div>,
  },
  {
    id: 'stock',
    header: () => <div className="text-right">配股 / 換股比例</div>,
    cell: ({ row }) => <div className="text-right tabular-nums">{formatRatio(row.original.stock_dividend_ratio ?? row.original.ratio)}</div>,
  },
  { id: 'payment', header: '發放日', cell: ({ row }) => formatTradeDate(row.original.payment_date ?? row.original.effective_date, false) },
]

const ALL = 'all'

export function CalendarPage() {
  useDocumentTitle('除權息行事曆')
  const today = taipeiToday()
  const { params, update } = useListParams({ pageSize: 50, filters: ['start', 'end', 'type'] })
  const start = (params.start as string) || addDays(today, -7)
  const end = (params.end as string) || addDays(today, 60)
  const list = useCorporateActions({ start, end, type: params.type as string, page: params.page, page_size: params.pageSize })

  return (
    <>
      <PageHeader title="除權息行事曆" description="除權除息預告與分割、減資（依除權息日排序）" />
      <DataTable
        tableId="corporate-actions"
        columns={columns}
        data={list.data?.items}
        total={list.data?.total ?? 0}
        params={params}
        onParamsChange={update}
        getRowId={(r) => r.id}
        isLoading={list.isLoading}
        isFetching={list.isFetching}
        error={list.error}
        onRetry={() => list.refetch()}
        toolbar={() => (
          <>
            <Input type="date" value={start} onChange={(e) => update({ start: e.target.value || undefined })} aria-label="開始日期" className="w-44" />
            <span className="text-muted-foreground text-sm">至</span>
            <Input type="date" value={end} onChange={(e) => update({ end: e.target.value || undefined })} aria-label="結束日期" className="w-44" />
            <Select value={(params.type as string) ?? ALL} onValueChange={(v) => update({ type: v === ALL ? undefined : v })}>
              <SelectTrigger className="w-28" aria-label="類型">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>全部類型</SelectItem>
                {(Object.keys(ACTION_LABELS) as CorporateActionType[]).map((t) => (
                  <SelectItem key={t} value={t}>
                    {ACTION_LABELS[t]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </>
        )}
      />
    </>
  )
}
