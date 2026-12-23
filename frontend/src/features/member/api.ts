/** 會員功能：自選股（/me/watchlist）、追蹤通知 webhook（/me/webhooks）。都需登入。 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { toPaginated } from '@/api/adapters'
import { api } from '@/api/client'
import { useSession } from '@/features/auth/session'
import type { Market } from '@/features/market/types'

// ── 自選股 ──
export interface WatchItem {
  symbol: string
  market: Market
  name: string
  short_name: string
  kind: 'stock' | 'etf'
  sort_order: number
  added_at: string | null
  trade_date: string | null
  close: string | null
  change: string | null
  change_percent: string | null
}

export const memberKeys = {
  watchlist: ['me', 'watchlist'] as const,
  webhooks: ['me', 'webhooks'] as const,
  events: ['me', 'webhook-events'] as const,
  deliveries: (id: string) => ['me', 'webhook-deliveries', id] as const,
}

const WATCH = '/me/watchlist'

/** 未登入時不查詢（回傳 data undefined） */
export function useWatchlist() {
  const { isAuthenticated } = useSession()
  return useQuery({
    queryKey: memberKeys.watchlist,
    queryFn: ({ signal }) => api.get<WatchItem[]>(WATCH, undefined, signal),
    enabled: isAuthenticated,
  })
}

function useWatchMutation<V>(fn: (v: V) => Promise<WatchItem[]>, success?: (v: V) => string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: (items, v) => {
      qc.setQueryData(memberKeys.watchlist, items)          // 後端回傳更新後的清單
      if (success) toast.success(success(v))
    },
  })
}

export const useAddWatch = () =>
  useWatchMutation((symbol: string) => api.put<WatchItem[]>(`${WATCH}/${encodeURIComponent(symbol)}`), (s) => `已將 ${s} 加入自選股`)

export const useRemoveWatch = () =>
  useWatchMutation((symbol: string) => api.delete<WatchItem[]>(`${WATCH}/${encodeURIComponent(symbol)}`), (s) => `已將 ${s} 移出自選股`)

export const useReorderWatch = () => useWatchMutation((symbols: string[]) => api.put<WatchItem[]>(WATCH, { symbols }))

// ── 追蹤通知 webhook ──
export interface Webhook {
  id: string
  name: string
  url: string
  events: string[]
  is_active: boolean
  disabled_reason: string | null
  secret_hint: string
  consecutive_failures: number
  last_success_at: string | null
  last_failure_at: string | null
  created_at: string | null
}

export interface WebhookCreated extends Webhook {
  secret: string
}

export interface WebhookEvent {
  event: string
  description: string
}

export interface Delivery {
  id: string
  event: string
  status: 'pending' | 'success' | 'failed'
  attempts: number
  response_status: number | null
  error: string | null
  duration_ms: number | null
  next_attempt_at: string | null
  created_at: string | null
  delivered_at: string | null
}

export const DELIVERY_STATUS: Record<Delivery['status'], { label: string; variant: 'secondary' | 'success' | 'destructive' }> = {
  pending: { label: '等待重試', variant: 'secondary' },
  success: { label: '成功', variant: 'success' },
  failed: { label: '失敗', variant: 'destructive' },
}

const HOOKS = '/me/webhooks'

export const useWebhooks = () =>
  useQuery({ queryKey: memberKeys.webhooks, queryFn: ({ signal }) => api.get<Webhook[]>(HOOKS, undefined, signal) })

export const useWebhookEvents = () =>
  useQuery({
    queryKey: memberKeys.events,
    queryFn: ({ signal }) => api.get<WebhookEvent[]>(`${HOOKS}/events`, undefined, signal),
    staleTime: Infinity,
  })

export const useDeliveries = (id: string | null) =>
  useQuery({
    queryKey: memberKeys.deliveries(id ?? ''),
    // 最近 50 筆
    queryFn: async ({ signal }) => toPaginated<Delivery>(await api.get(`${HOOKS}/${id}/deliveries`, { page_size: 50 }, signal)).items,
    enabled: !!id,
  })

function useHookMutation<V, R>(fn: (v: V) => Promise<R>, success?: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      if (success) toast.success(success)
      return qc.invalidateQueries({ queryKey: ['me'] })
    },
  })
}

export interface WebhookInput {
  url: string
  name: string
  events: string[]
}

export const useCreateWebhook = () => useHookMutation((body: WebhookInput) => api.post<WebhookCreated>(HOOKS, body))

export const useUpdateWebhook = () =>
  useHookMutation(({ id, ...patch }: Partial<WebhookInput> & { id: string; is_active?: boolean }) => api.patch<Webhook>(`${HOOKS}/${id}`, patch), '已儲存')

export const useRotateWebhook = () => useHookMutation((id: string) => api.post<WebhookCreated>(`${HOOKS}/${id}/rotate-secret`))

export const useDeleteWebhook = () => useHookMutation((id: string) => api.delete(`${HOOKS}/${id}`), '已刪除')

export const useTestWebhook = () =>
  useHookMutation((id: string) => api.post<Delivery>(`${HOOKS}/${id}/test`))
