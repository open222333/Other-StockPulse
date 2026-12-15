import { Loader2, Play, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'

import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { DataTablePagination } from '@/components/data-table/pagination'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import {
  RUN_STATUS,
  useCrawlerJobs,
  useCrawlerRuns,
  useRunCrawler,
  useUpdateCrawler,
  type CrawlerJob,
  type NewsFeed,
} from '@/features/admin/api'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { useListParams } from '@/hooks/use-list-params'
import { formatDateTime, formatNumber, formatRelative } from '@/lib/format'

function StatusBadge({ status }: { status: keyof typeof RUN_STATUS }) {
  const s = RUN_STATUS[status]
  return (
    <Badge variant={s.variant}>
      {status === 'running' && <Loader2 className="animate-spin" />}
      {s.label}
    </Badge>
  )
}

function FeedsEditor({ job }: { job: CrawlerJob }) {
  const update = useUpdateCrawler()
  const [feeds, setFeeds] = useState<NewsFeed[]>(job.config.feeds ?? [])
  const [draft, setDraft] = useState<NewsFeed>({ name: '', url: '' })
  const dirty = JSON.stringify(feeds) !== JSON.stringify(job.config.feeds ?? [])
  const canAdd = draft.name.trim() && /^https?:\/\//.test(draft.url.trim())

  return (
    <div className="flex flex-col gap-2 border-t pt-3">
      <Label>新聞來源（RSS / Atom）</Label>
      {feeds.length === 0 && <p className="text-muted-foreground text-xs">尚未設定，新聞工作會略過</p>}
      {feeds.map((f, i) => (
        <div key={`${f.name}-${i}`} className="flex items-center gap-2 text-sm">
          <span className="w-28 shrink-0 truncate font-medium">{f.name}</span>
          <span className="text-muted-foreground min-w-0 flex-1 truncate">{f.url}</span>
          <Button variant="ghost" size="icon-sm" aria-label={`移除 ${f.name}`} onClick={() => setFeeds(feeds.filter((_, j) => j !== i))}>
            <Trash2 />
          </Button>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <Input className="w-32" placeholder="名稱" aria-label="來源名稱" value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} />
        <Input className="min-w-48 flex-1" placeholder="https://…/rss" aria-label="RSS 網址" value={draft.url} onChange={(e) => setDraft({ ...draft, url: e.target.value })} />
        <Button
          variant="outline"
          size="sm"
          disabled={!canAdd}
          onClick={() => {
            setFeeds([...feeds, { name: draft.name.trim(), url: draft.url.trim() }])
            setDraft({ name: '', url: '' })
          }}
        >
          <Plus /> 加入
        </Button>
        <Button size="sm" disabled={!dirty || update.isPending} onClick={() => update.mutate({ name: job.name, patch: { config: { ...job.config, feeds } } })}>
          儲存來源
        </Button>
      </div>
    </div>
  )
}

function JobCard({ job }: { job: CrawlerJob }) {
  const update = useUpdateCrawler()
  const run = useRunCrawler()
  const [schedule, setSchedule] = useState(job.schedule)
  const running = job.last_run?.status === 'running'

  return (
    <Card className="gap-3">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          {job.title}
          <span className="text-muted-foreground font-mono text-xs font-normal">{job.name}</span>
        </CardTitle>
        <CardDescription>{job.description}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        <div className="flex flex-wrap items-center gap-3">
          <div className="flex items-center gap-2">
            <Switch
              id={`enabled-${job.name}`}
              checked={job.enabled}
              disabled={update.isPending}
              onCheckedChange={(enabled) => update.mutate({ name: job.name, patch: { enabled } })}
            />
            <Label htmlFor={`enabled-${job.name}`}>排程{job.enabled ? '啟用' : '停用'}</Label>
          </div>
          <form
            className="flex items-center gap-2"
            onSubmit={(e) => {
              e.preventDefault()
              update.mutate({ name: job.name, patch: { schedule } })
            }}
          >
            <Input value={schedule} onChange={(e) => setSchedule(e.target.value)} className="w-40 font-mono text-xs" aria-label={`${job.title}排程（cron）`} />
            <Button type="submit" variant="outline" size="sm" disabled={schedule === job.schedule || update.isPending}>
              儲存
            </Button>
          </form>
          <Button size="sm" className="ml-auto" disabled={running || run.isPending} onClick={() => run.mutate(job.name)}>
            {running ? <Loader2 className="animate-spin" /> : <Play />} 立即執行
          </Button>
        </div>
        <p className="text-muted-foreground text-xs">
          cron 為台北時間（分 時 日 月 週），例如 <code>40 14 * * 1-5</code> = 週一至週五 14:40
          {job.next_run_at && `；下次執行 ${formatDateTime(job.next_run_at)}`}
        </p>
        <div className="bg-muted/40 rounded-md p-2 text-xs">
          {job.last_run ? (
            <div className="flex flex-col gap-1">
              <div className="flex items-center gap-2">
                <StatusBadge status={job.last_run.status} />
                <span className="text-muted-foreground">
                  {job.last_run.started_at && formatRelative(job.last_run.started_at)} · {job.last_run.trigger === 'manual' ? '手動' : '排程'} ·{' '}
                  {formatNumber(job.last_run.rows)} 筆
                </span>
              </div>
              {job.last_run.message && <p className="break-all">{job.last_run.message}</p>}
            </div>
          ) : (
            <span className="text-muted-foreground">尚未執行</span>
          )}
        </div>
        {job.name === 'news' && <FeedsEditor key={JSON.stringify(job.config.feeds)} job={job} />}
      </CardContent>
    </Card>
  )
}

const ALL = 'all'

export function CrawlersPage() {
  useDocumentTitle('爬蟲狀態')
  const jobs = useCrawlerJobs()
  const { params, update } = useListParams({ pageSize: 20, filters: ['job', 'status'] })
  const runs = useCrawlerRuns({ job: params.job as string, status: params.status as string, page: params.page, page_size: params.pageSize })

  return (
    <>
      <PageHeader title="爬蟲狀態" description="資料來源排程、手動執行與執行紀錄；官方網址或欄位改版時，失敗訊息會列出實際欄位" />
      {jobs.error ? (
        <Card>
          <ErrorState error={jobs.error} onRetry={() => jobs.refetch()} />
        </Card>
      ) : jobs.isLoading ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {[0, 1, 2, 3].map((i) => (
            <Skeleton key={i} className="h-52 rounded-xl" />
          ))}
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {jobs.data?.map((j) => (
            <JobCard key={`${j.name}-${j.schedule}`} job={j} />
          ))}
        </div>
      )}

      <Card className="gap-3">
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
          <CardTitle className="text-base">執行紀錄</CardTitle>
          <div className="flex gap-2">
            <Select value={(params.job as string) ?? ALL} onValueChange={(v) => update({ job: v === ALL ? undefined : v })}>
              <SelectTrigger size="sm" className="w-32" aria-label="工作">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>全部工作</SelectItem>
                {jobs.data?.map((j) => (
                  <SelectItem key={j.name} value={j.name}>
                    {j.title}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={(params.status as string) ?? ALL} onValueChange={(v) => update({ status: v === ALL ? undefined : v })}>
              <SelectTrigger size="sm" className="w-28" aria-label="狀態">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>全部狀態</SelectItem>
                {Object.entries(RUN_STATUS).map(([k, v]) => (
                  <SelectItem key={k} value={k}>
                    {v.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          {runs.isLoading ? (
            <Skeleton className="h-40 w-full" />
          ) : runs.error ? (
            <ErrorState error={runs.error} onRetry={() => runs.refetch()} />
          ) : !runs.data?.items.length ? (
            <EmptyState title="沒有紀錄" />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>時間</TableHead>
                  <TableHead>工作</TableHead>
                  <TableHead>狀態</TableHead>
                  <TableHead className="text-right">筆數</TableHead>
                  <TableHead>說明</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {runs.data.items.map((r) => (
                  <TableRow key={r.id}>
                    <TableCell className="text-xs whitespace-nowrap">
                      {r.started_at && formatDateTime(r.started_at)}
                      <div className="text-muted-foreground">{r.trigger === 'manual' ? '手動' : '排程'}</div>
                    </TableCell>
                    <TableCell>{jobs.data?.find((j) => j.name === r.job)?.title ?? r.job}</TableCell>
                    <TableCell>
                      <StatusBadge status={r.status} />
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{formatNumber(r.rows)}</TableCell>
                    <TableCell className="max-w-md text-xs break-all whitespace-normal">{r.message}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          <DataTablePagination page={params.page ?? 1} pageSize={params.pageSize ?? 20} total={runs.data?.total ?? 0} onChange={update} />
        </CardContent>
      </Card>
    </>
  )
}
