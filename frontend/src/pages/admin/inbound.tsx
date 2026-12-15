import { Copy, KeyRound, Plus, Trash2 } from 'lucide-react'
import { useState } from 'react'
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
  useCreateSource,
  useDeleteSource,
  useInboundEvents,
  useInboundSources,
  useInboundTypes,
  useRotateSource,
  useUpdateSource,
  type InboundSource,
  type InboundSourceCreated,
} from '@/features/admin/api'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { formatDateTime, formatRelative } from '@/lib/format'

/** secret 只顯示這一次 */
function SecretDialog({ source, onClose }: { source: InboundSourceCreated | null; onClose: () => void }) {
  return (
    <Dialog open={!!source} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>請保存 secret</DialogTitle>
          <DialogDescription>secret 只會顯示這一次，關閉後無法再查看；遺失請重設。用法見 docs/webhooks.md。</DialogDescription>
        </DialogHeader>
        {source && (
          <div className="flex flex-col gap-3 text-sm">
            <div>
              <Label className="mb-1">推送網址</Label>
              <code className="bg-muted block rounded p-2 text-xs break-all">{source.endpoint}</code>
            </div>
            <div>
              <Label className="mb-1">Secret</Label>
              <div className="flex gap-2">
                <code className="bg-muted flex-1 rounded p-2 text-xs break-all" data-testid="secret">
                  {source.secret}
                </code>
                <Button
                  variant="outline"
                  size="icon-sm"
                  aria-label="複製 secret"
                  onClick={() => navigator.clipboard?.writeText(source.secret).then(() => toast.success('已複製'))}
                >
                  <Copy />
                </Button>
              </div>
            </div>
            <Button onClick={onClose}>我已保存</Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}

function CreateDialog({ open, onOpenChange, onCreated }: { open: boolean; onOpenChange: (o: boolean) => void; onCreated: (s: InboundSourceCreated) => void }) {
  const types = useInboundTypes()
  const create = useCreateSource()
  const [name, setName] = useState('')
  const [allowed, setAllowed] = useState<string[]>([])
  const valid = /^[a-z0-9][a-z0-9_-]{1,99}$/.test(name)
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>新增推送來源</DialogTitle>
          <DialogDescription>讓自己的爬蟲或第三方服務以簽章推送新聞、公告等資料</DialogDescription>
        </DialogHeader>
        <form
          className="flex flex-col gap-4"
          onSubmit={(e) => {
            e.preventDefault()
            create.mutate(
              { name, allowed_types: allowed },
              {
                onSuccess: (s) => {
                  onOpenChange(false)
                  setName('')
                  setAllowed([])
                  onCreated(s)
                },
              },
            )
          }}
        >
          <div className="flex flex-col gap-2">
            <Label htmlFor="source-name">名稱</Label>
            <Input id="source-name" value={name} onChange={(e) => setName(e.target.value.toLowerCase())} placeholder="my-crawler" />
            <p className="text-muted-foreground text-xs">小寫英數字、底線、減號</p>
          </div>
          <div className="flex flex-col gap-2">
            <Label>允許的資料類型（不選 = 全部）</Label>
            {types.data?.map((t) => (
              <label key={t.type} className="flex items-start gap-2 text-sm">
                <Checkbox
                  checked={allowed.includes(t.type)}
                  onCheckedChange={(c) => setAllowed(c ? [...allowed, t.type] : allowed.filter((x) => x !== t.type))}
                  className="mt-0.5"
                />
                <span>
                  <code className="text-xs">{t.type}</code>
                  <span className="text-muted-foreground block text-xs">{t.description}</span>
                </span>
              </label>
            ))}
          </div>
          <Button type="submit" disabled={!valid || create.isPending}>
            建立
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function Events({ source }: { source: InboundSource }) {
  const events = useInboundEvents(source.id)
  if (events.isLoading) return <Skeleton className="h-20 w-full" />
  if (events.error) return <ErrorState error={events.error} onRetry={() => events.refetch()} />
  if (!events.data?.length) return <p className="text-muted-foreground text-xs">尚未收到推送</p>
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>時間</TableHead>
          <TableHead>類型</TableHead>
          <TableHead>狀態</TableHead>
          <TableHead>Delivery</TableHead>
          <TableHead>錯誤</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {events.data.map((e) => (
          <TableRow key={e.id}>
            <TableCell className="text-xs whitespace-nowrap">{e.received_at && formatDateTime(e.received_at)}</TableCell>
            <TableCell>
              <code className="text-xs">{e.type}</code>
            </TableCell>
            <TableCell>
              <Badge variant={e.status === 'processed' ? 'success' : 'destructive'}>{e.status === 'processed' ? '成功' : '失敗'}</Badge>
            </TableCell>
            <TableCell className="font-mono text-xs">{e.delivery_id}</TableCell>
            <TableCell className="max-w-xs text-xs break-all whitespace-normal">{e.error}</TableCell>
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export function InboundPage() {
  useDocumentTitle('外部推送')
  const sources = useInboundSources()
  const update = useUpdateSource()
  const rotate = useRotateSource()
  const remove = useDeleteSource()
  const [creating, setCreating] = useState(false)
  const [secret, setSecret] = useState<InboundSourceCreated | null>(null)
  const [confirm, setConfirm] = useState<{ kind: 'rotate' | 'delete'; source: InboundSource } | null>(null)
  const [openEvents, setOpenEvents] = useState<string | null>(null)

  return (
    <>
      <PageHeader
        title="外部推送"
        description="推送來源與收件紀錄（簽章規則見 docs/webhooks.md）"
        actions={
          <Button onClick={() => setCreating(true)}>
            <Plus /> 新增來源
          </Button>
        }
      />
      {sources.isLoading ? (
        <Skeleton className="h-40 w-full rounded-xl" />
      ) : sources.error ? (
        <Card>
          <ErrorState error={sources.error} onRetry={() => sources.refetch()} />
        </Card>
      ) : !sources.data?.length ? (
        <Card>
          <EmptyState title="尚無推送來源" description="建立來源後會產生推送網址與 secret" />
        </Card>
      ) : (
        sources.data.map((s) => (
          <Card key={s.id} className="gap-3">
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                {s.name}
                {!s.is_active && <Badge variant="secondary">已停用</Badge>}
              </CardTitle>
              <CardDescription className="break-all">
                <code className="text-xs">{s.endpoint}</code>
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-3 text-sm">
              <div className="flex flex-wrap items-center gap-3">
                <div className="flex items-center gap-2">
                  <Switch
                    id={`active-${s.id}`}
                    checked={s.is_active}
                    onCheckedChange={(is_active) => update.mutate({ id: s.id, is_active })}
                  />
                  <Label htmlFor={`active-${s.id}`}>{s.is_active ? '啟用中' : '已停用'}</Label>
                </div>
                <span className="text-muted-foreground text-xs">
                  類型：{s.allowed_types.length ? s.allowed_types.join('、') : '全部'} · secret {s.secret_hint} · 最後收到{' '}
                  {s.last_received_at ? formatRelative(s.last_received_at) : '—'}
                </span>
                <div className="ml-auto flex gap-2">
                  <Button variant="outline" size="sm" onClick={() => setOpenEvents(openEvents === s.id ? null : s.id)}>
                    {openEvents === s.id ? '收起紀錄' : '收件紀錄'}
                  </Button>
                  <Button variant="outline" size="sm" onClick={() => setConfirm({ kind: 'rotate', source: s })}>
                    <KeyRound /> 重設 secret
                  </Button>
                  <Button variant="ghost" size="icon-sm" aria-label={`刪除 ${s.name}`} onClick={() => setConfirm({ kind: 'delete', source: s })}>
                    <Trash2 />
                  </Button>
                </div>
              </div>
              {openEvents === s.id && <Events source={s} />}
            </CardContent>
          </Card>
        ))
      )}
      <CreateDialog open={creating} onOpenChange={setCreating} onCreated={setSecret} />
      <SecretDialog source={secret} onClose={() => setSecret(null)} />
      <ConfirmDialog
        open={!!confirm}
        onOpenChange={(o) => !o && setConfirm(null)}
        title={confirm?.kind === 'delete' ? `刪除「${confirm?.source.name}」？` : `重設「${confirm?.source.name}」的 secret？`}
        description={confirm?.kind === 'delete' ? '收件紀錄會一併刪除，無法復原。' : '舊的 secret 立即失效，推送端需改用新的 secret。'}
        confirmText={confirm?.kind === 'delete' ? '刪除' : '重設'}
        destructive
        onConfirm={() => {
          if (!confirm) return
          if (confirm.kind === 'delete') remove.mutate(confirm.source.id)
          else rotate.mutate(confirm.source.id, { onSuccess: setSecret })
          setConfirm(null)
        }}
      />
    </>
  )
}
