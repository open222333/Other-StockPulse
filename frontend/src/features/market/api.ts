import { keepPreviousData, useQuery } from '@tanstack/react-query'

import { toPaginated } from '@/api/adapters'
import { api } from '@/api/client'

import type { Announcement, CorporateAction, Institutional, MarketOverview, NewsItem, Stock, StockPrices } from './types'

type Q = Record<string, string | number | undefined>

export const marketKeys = {
  all: ['market'] as const,
  overview: () => [...marketKeys.all, 'overview'] as const,
  stocks: (q: Q) => [...marketKeys.all, 'stocks', q] as const,
  stock: (symbol: string) => [...marketKeys.all, 'stock', symbol] as const,
  prices: (symbol: string, start: string, end: string) => [...marketKeys.all, 'prices', symbol, start, end] as const,
  actions: (q: Q) => [...marketKeys.all, 'corporate-actions', q] as const,
  institutional: (q: Q) => [...marketKeys.all, 'institutional', q] as const,
  announcements: (q: Q) => [...marketKeys.all, 'announcements', q] as const,
  news: (q: Q) => [...marketKeys.all, 'news', q] as const,
}

const list = <T,>(path: string, q: Q) => async ({ signal }: { signal: AbortSignal }) =>
  toPaginated<T>(await api.get(path, q, signal))

export const useMarketOverview = () =>
  useQuery({
    queryKey: marketKeys.overview(),
    queryFn: ({ signal }) => api.get<MarketOverview>('/market/overview', undefined, signal),
  })

export const useStocks = (q: Q, enabled = true) =>
  useQuery({ queryKey: marketKeys.stocks(q), queryFn: list<Stock>('/stocks', q), placeholderData: keepPreviousData, enabled })

export const useStock = (symbol: string) =>
  useQuery({
    queryKey: marketKeys.stock(symbol),
    queryFn: ({ signal }) => api.get<Stock>(`/stocks/${encodeURIComponent(symbol)}`, undefined, signal),
  })

export const useStockPrices = (symbol: string, start: string, end: string) =>
  useQuery({
    queryKey: marketKeys.prices(symbol, start, end),
    queryFn: ({ signal }) =>
      api.get<StockPrices>(`/stocks/${encodeURIComponent(symbol)}/prices`, { start, end }, signal),
    placeholderData: keepPreviousData,
  })

export const useCorporateActions = (q: Q) =>
  useQuery({ queryKey: marketKeys.actions(q), queryFn: list<CorporateAction>('/corporate-actions', q), placeholderData: keepPreviousData })

export const useInstitutional = (q: Q) =>
  useQuery({ queryKey: marketKeys.institutional(q), queryFn: list<Institutional>('/institutional', q), placeholderData: keepPreviousData })

export const useAnnouncements = (q: Q) =>
  useQuery({ queryKey: marketKeys.announcements(q), queryFn: list<Announcement>('/announcements', q), placeholderData: keepPreviousData })

export const useNews = (q: Q) =>
  useQuery({ queryKey: marketKeys.news(q), queryFn: list<NewsItem>('/news', q), placeholderData: keepPreviousData })
