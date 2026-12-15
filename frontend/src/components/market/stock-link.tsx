import { Link } from 'react-router'

import { Badge } from '@/components/ui/badge'
import { MARKET_LABELS, type Market } from '@/features/market/types'

/** 股票連結：代號 + 簡稱，連到個股頁 /stocks/{symbol} */
export function StockLink({ symbol, name, market }: { symbol: string; name?: string; market?: Market }) {
  return (
    <Link to={`/stocks/${symbol}`} className="hover:text-primary inline-flex items-center gap-1.5 hover:underline">
      <span className="font-medium tabular-nums">{symbol}</span>
      {name && <span>{name}</span>}
      {market && (
        <Badge variant="outline" className="px-1 py-0 text-[10px] font-normal">
          {MARKET_LABELS[market]}
        </Badge>
      )}
    </Link>
  )
}
