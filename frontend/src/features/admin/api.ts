/** 管理後台：爬蟲工作、外部推送來源（後端 /admin/*，需管理員） */
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'

import { toPaginated } from '@/api/adapters'
import { api } from '@/api/client'

export type RunStatus = 'running' | 'success' | 'failed' | 'skipped'

export const RUN_STATUS: Record<RunStatus, { label: string; variant: 'secondary' | 'success' | 'destructive' | 'warning' }> = {
  running: { label: '執行中', variant: 'secondary' },
  success: { label: '成功', variant: 'success' },
  failed: { label: '失敗', variant: 'destructive' },
  skipped: { label: '略過', variant: 'warning' },
}

export interface CrawlerRun {
  id: string
  job: string
  status: RunStatus
  trigger: 'schedule' | 'manual'
  rows: number
  message: string
  started_at: string | null
  finished_at: string | null
}

export interface NewsFeed {
  name: string
  url: string
}

export interface CrawlerJob {
  name: string
  title: string
  description: string
  enabled: boolean
  schedule: string
  config: { urls?: Record<string, string>; feeds?: NewsFeed[]; [k: string]: unknown }
  next_run_at: string | null
  last_run: CrawlerRun | null
}

export interface CrawlerJobPatch {
  enabled?: boolean
  schedule?: string
  config?: CrawlerJob['config']
}

export const adminKeys = {
  crawlers: ['admin', 'crawlers'] as const,
  runs: (q: Record<string, string | number | undefined>) => ['admin', 'crawler-runs', q] as const,
  sources: ['admin', 'inbound-sources'] as const,
  sourceTypes: ['admin', 'inbound-types'] as const,
  events: (id: string) => ['admin', 'inbound-events', id] as const,
}

export const useCrawlerJobs = () =>
  useQuery({
    queryKey: adminKeys.crawlers,
    queryFn: ({ signal }) => api.get<CrawlerJob[]>('/admin/crawlers', undefined, signal),
    // 有工作在執行時每 3 秒更新一次
    refetchInterval: (q) => (q.state.data?.some((j) => j.last_run?.status === 'running') ? 3000 : false),
  })

export const useCrawlerRuns = (q: Record<string, string | number | undefined>) =>
  useQuery({
    queryKey: adminKeys.runs(q),
    queryFn: async ({ signal }) => toPaginated<CrawlerRun>(await api.get('/admin/crawlers/runs', q, signal)),
    placeholderData: keepPreviousData,
  })

function useInvalidateCrawlers() {
  const qc = useQueryClient()
  return () => Promise.all([qc.invalidateQueries({ queryKey: adminKeys.crawlers }), qc.invalidateQueries({ queryKey: ['admin', 'crawler-runs'] })])
}

export function useUpdateCrawler() {
  const invalidate = useInvalidateCrawlers()
  return useMutation({
    mutationFn: ({ name, patch }: { name: string; patch: CrawlerJobPatch }) => api.patch<CrawlerJob>(`/admin/crawlers/${name}`, patch),
    onSuccess: () => {
      toast.success('已儲存')
      return invalidate()
    },
  })
}

export function useRunCrawler() {
  const invalidate = useInvalidateCrawlers()
  return useMutation({
    mutationFn: (name: string) => api.post<CrawlerRun>(`/admin/crawlers/${name}/run`),
    onSuccess: () => {
      toast.info('已開始執行，結果會顯示在執行紀錄')
      return invalidate()
    },
  })
}

// ── 外部推送來源（inbound）──
export interface InboundSource {
  id: string
  name: string
  endpoint: string
  allowed_types: string[]
  is_active: boolean
  secret_hint: string
  last_received_at: string | null
  created_at: string | null
}

export interface InboundSourceCreated extends InboundSource {
  secret: string
}

export interface InboundType {
  type: string
  description: string
}

export interface InboundEvent {
  id: string
  delivery_id: string
  type: string
  status: string
  result: Record<string, unknown>
  error: string | null
  received_at: string | null
}

const SOURCES = '/admin/inbound-sources'

export const useInboundSources = () =>
  useQuery({
    queryKey: adminKeys.sources,
    // 來源數量少，一次取最多 200 筆
    queryFn: async ({ signal }) => toPaginated<InboundSource>(await api.get(SOURCES, { page_size: 200 }, signal)).items,
  })

export const useInboundTypes = () =>
  useQuery({
    queryKey: adminKeys.sourceTypes,
    queryFn: ({ signal }) => api.get<InboundType[]>(`${SOURCES}/types`, undefined, signal),
    staleTime: Infinity,
  })

export const useInboundEvents = (id: string | null) =>
  useQuery({
    queryKey: adminKeys.events(id ?? ''),
    queryFn: async ({ signal }) => toPaginated<InboundEvent>(await api.get(`${SOURCES}/${id}/events`, { page_size: 50 }, signal)).items,
    enabled: !!id,
  })

function useSourceMutation<V, R>(fn: (v: V) => Promise<R>, success?: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      if (success) toast.success(success)
      return qc.invalidateQueries({ queryKey: adminKeys.sources })
    },
  })
}

export const useCreateSource = () =>
  useSourceMutation((body: { name: string; allowed_types: string[] }) => api.post<InboundSourceCreated>(SOURCES, body))

export const useUpdateSource = () =>
  useSourceMutation(({ id, ...patch }: { id: string; is_active?: boolean; allowed_types?: string[] }) =>
    api.patch<InboundSource>(`${SOURCES}/${id}`, patch),
  )

export const useRotateSource = () => useSourceMutation((id: string) => api.post<InboundSourceCreated>(`${SOURCES}/${id}/rotate-secret`))

export const useDeleteSource = () => useSourceMutation((id: string) => api.delete(`${SOURCES}/${id}`), '已刪除')

// ── 使用者管理 ──
export interface AdminUser {
  id: string
  username: string
  name: string
  email: string | null
  role: 'admin' | 'operator' | 'viewer'
  is_active: boolean
  created_at: string | null
  last_login_at: string | null
  watchlist_count: number
  webhook_count: number
}

export type AdminUserQuery = Record<string, string | number | undefined>

export const userKeys = {
  list: (q: AdminUserQuery) => ['admin', 'users', q] as const,
}

export const useAdminUsers = (q: AdminUserQuery) =>
  useQuery({
    queryKey: userKeys.list(q),
    queryFn: async ({ signal }) => toPaginated<AdminUser>(await api.get('/admin/users', q, signal)),
    placeholderData: keepPreviousData,
  })

export function useUpdateUser() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, ...patch }: { id: string; role?: AdminUser['role']; is_active?: boolean; name?: string }) =>
      api.patch<AdminUser>(`/admin/users/${id}`, patch),
    onSuccess: () => {
      toast.success('已更新')
      return qc.invalidateQueries({ queryKey: ['admin', 'users'] })
    },
  })
}

export const useResetPassword = () =>
  useMutation({
    mutationFn: ({ id, new_password }: { id: string; new_password?: string }) =>
      api.post<{ temporary_password: string | null }>(`/admin/users/${id}/reset-password`, new_password ? { new_password } : {}),
  })
