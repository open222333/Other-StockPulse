import { Copy, KeyRound, Plus, Send, Star, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/common/confirm-dialog'
import { PageHeader } from '@/components/common/page-header'
import { EmptyState, ErrorState } from '@/components/common/states'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Checkbox } from '@/components/ui/checkbox'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Skeleton } from '@/components/ui/skeleton'
import { Switch } from '@/components/ui/switch'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import {
  DELIVERY_STATUS,
  useCreateWebhook,
  useDeleteWebhook,
  useDeliveries,
  useRotateWebhook,
  useTestWebhook,
  useUpdateWebhook,
  useWatchlist,
  useWebhookEvents,
  useWebhooks,
  type Webhook,
  type WebhookCreated,
} from '@/features/member/api'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { formatDateTime, formatRelative } from '@/lib/format'

/** secret 只顯示這一次 */
function SecretDialog({ hook, onClose }: { hook: WebhookCreated | null; onClose: () => void }) {
  return (
    <Dialog open={!!hook} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>請保存 secret</DialogTitle>
          <DialogDescription>
            secret 只會顯示這一次，關閉後無法再查看；遺失請重設。接收端用它驗證 X-StockPulse-Signature 簽章，確認通知真的來自 StockPulse。
          </DialogDescription>
        </DialogHeader>
        {hook && (
          <div className="flex flex-col gap-3 text-sm">
            <div className="flex gap-2">
              <code className="bg-muted flex-1 rounded p-2 text-xs break-all" data-testid="secret">
                {hook.secret}
              </code>
              <Button
                variant="outline"
                size="icon-sm"
                aria-label="複製 secret"
                onClick={() => navigator.clipboard?.writeText(hook.secret).then(() => toast.success('已複製'))}
              >
                <Copy />
              </Button>
            </div>
            <Button onClick={onClose}>我已保存</Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}

function EventChoices({ value, onChange }: { value: string[]; onChange: (v: string[]) => void }) {
  const events = useWebhookEvents()
  return (
    <div className="flex flex-col gap-2">
      <Label>通知事件（不選 = 全部）</Label>
      {events.data?.map((e) => (
        <label key={e.event} className="flex items-start gap-2 text-sm">
          <Checkbox
            checked={value.includes(e.event)}
            onCheckedChange={(c) => onChange(c ? [...value, e.event] : value.filter((x) => x !== e.event))}
            className="mt-0.5"
            aria-label={e.event}
          />
          <span>
            {e.description}
            <code className="text-muted-foreground block text-xs">{e.event}</code>
          </span>
        </label>
      ))}
    </div>
  )
}

function CreateDialog({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; onCreated: (h: WebhookCreated) => void }) {
  const create = useCreateWebhook()
  const [url, setUrl] = useState('')
  const [name, setName] = useState('')
  const [events, setEvents] = useState<string[]>([])
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>新增 webhook</DialogTitle>
          <DialogDescription>StockPulse 會以 HTTPS POST 把自選股的事件送到這個網址（JSON，附 HMAC 簽章）</DialogDescription>
        </DialogHeader>
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault()
            create.mutate(
              { url: url.trim(), name: name.trim(), events },
              {
                onSuccess: (h) => {
                  onOpenChange(false)
                  setUrl('')
                  setName('')
                  setEvents([])
                  onCreated(h)
                },
              },
            )
          }}
        >
          <div className="flex flex-col gap-2">
            <Label htmlFor="hook-url">網址</Label>
            <Input id="hook-url" type="url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://example.com/stockpulse-hook" />
            <p className="text-muted-foreground text-xs">必須是 https，不可指向本機或內網</p>
          </div>
          <div className="flex flex-col gap-2">
            <Label htmlFor="hook-name">名稱（選填）</Label>
            <Input id="hook-name" value={name} onChange={(e) => setName(e.target.value)} maxLength={100} placeholder="我的通知" />
          </div>
          <EventChoices value={events} onChange={setEvents} />
          <Button type="submit" disabled={!url.trim().startsWith('https://') || create.isPending}>
            建立
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function Deliveries({ hook }: { hook: Webhook }) {
  const list = useDeliveries(hook.id)
  if (list.isLoading) return <Skeleton className="h-20 w-full" />
  if (list.error) return <ErrorState error={list.error} onRetry={() => list.refetch()} />
  if (!list.data?.length) return <p className="text-muted-foreground text-xs">尚未送出任何通知</p>
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>時間</TableHead>
          <TableHead>事件</TableHead>
          <TableHead>狀態</TableHead>
          <TableHead className="text-right">次數</TableHead>
          <TableHead>回應</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {list.data.map((d) => (
          <TableRow key={d.id}>
            <TableCell className="text-xs whitespace-nowrap">{d.created_at && formatDateTime(d.created_at)}</TableCell>
            <TableCell>
              <code className="text-xs">{d.event}</code>
            </TableCell>
            <TableCell>
              <Badge variant={DELIVERY_STATUS[d.status].variant}>{DELIVERY_STATUS[d.status].label}</Badge>
            </TableCell>
            <TableCell className="text-right tabular-nums">{d.attempts}</TableCell>
            <TableCell className="max-w-xs text-xs break-all whitespace-normal">
              {d.error ?? (d.response_status ? `HTTP ${d.response_status}` : '—')}
              {d.status === 'pending' && d.next_attempt_at && (
                <span className="text-muted-foreground block">下次重試 {formatDateTime(d.next_attempt_at)}</span>
              )}
            </TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function NotificationsPage() {
  useDocumentTitle('追蹤通知')
  const hooks = useWebhooks()
  const watchlist = useWatchlist()
  const update = useUpdateWebhook()
  const rotate = useRotateWebhook()
  const remove = useDeleteWebhook()
  const test = useTestWebhook()
  const [creating, setCreating] = useState(false)
  const [secret, setSecret] = useState<WebhookCreated | null>(null)
  const [confirm, setConfirm] = useState<{ kind: 'rotate' | 'delete'; hook: Webhook } | null>(null)
  const [openLog, setOpenLog] = useState<string | null>(null)

  const sendTest = (h: Webhook) =>
    test.mutate(h.id, {
      onSuccess: (d) =>
        d.status === 'success'
          ? toast.success(`測試通知已送達（HTTP ${d.response_status}，${d.duration_ms ?? 0} ms）`)
          : toast.error(`測試通知失敗：${d.error ?? '未知錯誤'}`),
    })

  return (
    <>
      <PageHeader
        title="追蹤通知"
        description="自選股有新公告、新聞、法人資料或除權息時，推送到你指定的網址（例如自己的服務或自動化工具）"
        actions={
          <Button onClick={() => setCreating(true)}>
            <Plus /> 新增 webhook
          </Button>
        }
      />
      {watchlist.data && !watchlist.data.length && (
        <Card>
          <CardContent className="flex flex-wrap items-center gap-3 text-sm">
            <Star className="text-muted-foreground size-4" />
            <span>通知只針對自選股，目前還沒有自選股。</span>
            <Button variant="link" className="h-auto p-0" asChild>
              <Link to="/stocks">去加入</Link>
            </Button>
          </CardContent>
        </Card>
      )}
      {hooks.isLoading ? (
        <Skeleton className="h-40 w-full rounded-xl" />
      ) : hooks.error ? (
        <Card>
          <ErrorState error={hooks.error} onRetry={() => hooks.refetch()} />
        </Card>
      ) : !hooks.data?.length ? (
        <Card>
          <EmptyState title="尚未設定 webhook" description="建立後會產生 secret，用來驗證通知來源" />
        </Card>
      ) : (
        hooks.data.map((h) => (
          <Card key={h.id} className="gap-3">
            <CardHeader>
              <CardTitle className="flex flex-wrap items-center gap-2 text-base">
                {h.name || '未命名'}
                {!h.is_active && <Badge variant="secondary">已停用</Badge>}
                {h.consecutive_failures > 0 && h.is_active && <Badge variant="warning">連續失敗 {h.consecutive_failures} 次</Badge>}
              </CardTitle>
              <CardDescription className="break-all">
                <code className="text-xs">{h.url}</code>
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3 text-sm">
              {h.disabled_reason && <p className="text-destructive text-xs">{h.disabled_reason}；修好接收端後重新啟用即可</p>}
              <div className="flex flex-wrap items-center gap-3">
                <div className="flex items-center gap-2">
                  <Switch id={`active-${h.id}`} checked={h.is_active} onCheckedChange={(is_active) => update.mutate({ id: h.id, is_active })} />
                  <Label htmlFor={`active-${h.id}`}>{h.is_active ? '啟用中' : '已停用'}</Label>
                </div>
                <span className="text-muted-foreground text-xs">
                  事件：{h.events.length ? h.events.join('、') : '全部'} · secret {h.secret_hint} · 最近成功{' '}
                  {h.last_success_at ? formatRelative(h.last_success_at) : '—'}
                </span>
                <div className="ml-auto flex flex-wrap gap-2">
                  <Button variant="outline" size="sm" disabled={test.isPending} onClick={() => sendTest(h)}>
                    <Send /> 送出測試
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => setOpenLog(openLog === h.id ? null : h.id)}>
                    {openLog === h.id ? '收起紀錄' : '送出紀錄'}
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => setConfirm({ kind: 'rotate', hook: h })}>
                    <KeyRound /> 重設 secret
                  </Button>
                  <Button variant="ghost" size="icon-sm" aria-label={`刪除 ${h.name || h.url}`} onClick={() => setConfirm({ kind: 'delete', hook: h })}>
                    <Trash2 />
                  </Button>
                </div>
              </div>
              {openLog === h.id && <Deliveries hook={h} />}
            </CardContent>
          </Card>
        ))
      )}
      <p className="text-muted-foreground text-xs">
        通知格式：JSON，標頭含 X-StockPulse-Event、X-StockPulse-Delivery、X-StockPulse-Timestamp、X-StockPulse-Signature（HMAC-SHA256）。失敗會在 1
        分鐘至 6 小時內重試 5 次；接收端回 410 會立即停用。
      </p>
      <CreateDialog open={creating} onOpenChange={setCreating} onCreated={setSecret} />
      <SecretDialog hook={secret} onClose={() => setSecret(null)} />
      <ConfirmDialog
        open={!!confirm}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={confirm?.kind === 'delete' ? '刪除這個 webhook？' : '重設 secret？'}
        description={confirm?.kind === 'delete' ? '送出紀錄會一併刪除，無法復原。' : '舊的 secret 立即失效，接收端需改用新的 secret。'}
        confirmText={confirm?.kind === 'delete' ? '刪除' : '重設'}
        destructive
        onConfirm={() => {
          if (!confirm) return
          if (confirm.kind === 'delete') remove.mutate(confirm.hook.id)
          else rotate.mutate(confirm.hook.id, { onSuccess: setSecret })
          setConfirm(null)
        }}
      />
    </>
  )
}
