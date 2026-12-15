import type { ColumnDef } from '@tanstack/react-table'

import { PageHeader } from '@/components/common/page-header'
import { ColumnHeader } from '@/components/data-table/column-header'
import { DataTable } from '@/components/data-table/data-table'
import { Signed } from '@/components/market/change'
import { StockLink } from '@/components/market/stock-link'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { useInstitutional } from '@/features/market/api'
import type { Institutional } from '@/features/market/types'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { useListParams } from '@/hooks/use-list-params'
import { formatNetLots, formatTradeDate } from '@/lib/format'

const net = (key: keyof Pick<Institutional, 'foreign_net' | 'trust_net' | 'dealer_net' | 'total_net'>, title: string): ColumnDef<Institutional> => ({
  id: key,
  header: ({ column }) => (
    <div className="flex justify-end">
      <ColumnHeader column={column} title={title} className="ml-0" />
    </div>
  ),
  cell: ({ row }) => (
    <div className="text-right">
      <Signed value={row.original[key]}>{formatNetLots(row.original[key])}</Signed>
    </div>
  ),
})

const columns: ColumnDef<Institutional>[] = [
  {
    id: 'symbol',
    header: '股票',
    enableSorting: false,
    cell: ({ row }) => <StockLink symbol={row.original.symbol} name={row.original.name} market={row.original.market} />,
  },
  net('foreign_net', '外資'),
  net('trust_net', '投信'),
  net('dealer_net', '自營商'),
  net('total_net', '合計'),
]

const ALL = 'all'

export function InstitutionalPage() {
  useDocumentTitle('法人籌碼')
  const { params, update } = useListParams({ pageSize: 50, sort: 'total_net', order: 'desc', filters: ['date', 'market'] })
  const list = useInstitutional({
    date: params.date as string,
    market: params.market as string,
    sort: params.sort,
    order: params.order,
    page: params.page,
    page_size: params.pageSize,
  })
  const tradeDate = list.data?.items[0]?.trade_date

  return (
    <>
      <PageHeader
        title="法人籌碼"
        description={`三大法人買賣超（單位：張）${tradeDate ? `｜${formatTradeDate(tradeDate)}` : ''}；點欄位標題排序`}
      />
      <DataTable
        tableId="institutional"
        columns={columns}
        data={list.data?.items}
        total={list.data?.total ?? 0}
        params={params}
        onParamsChange={update}
        getRowId={(r) => `${r.symbol}-${r.trade_date}`}
        isLoading={list.isLoading}
        isFetching={list.isFetching}
        error={list.error}
        onRetry={() => list.refetch()}
        toolbar={() => (
          <>
            <Input
              type="date"
              value={(params.date as string) ?? ''}
              onChange={(e) => update({ date: e.target.value || undefined })}
              aria-label="交易日"
              className="w-44"
            />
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
          </>
        )}
      />
    </>
  )
}
