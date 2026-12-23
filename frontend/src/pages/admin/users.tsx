import type { ColumnDef } from '@tanstack/react-table'
import { Copy, KeyRound } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { ConfirmDialog } from '@/components/common/confirm-dialog'
import { PageHeader } from '@/components/common/page-header'
import { SearchBox } from '@/components/common/search-box'
import { DataTable } from '@/components/data-table/data-table'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { ROLE_LABELS } from '@/config/nav'
import { useAdminUsers, useResetPassword, useUpdateUser, type AdminUser } from '@/features/admin/api'
import { useAuth } from '@/features/auth/store'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { useListParams } from '@/hooks/use-list-params'
import { formatDateTime } from '@/lib/format'

const ALL = 'all'
const ROLES: AdminUser['role'][] = ['admin', 'operator', 'viewer']

function TempPasswordDialog({ value, onClose }: { value: { user: string; password: string } | null; onClose: () => void }) {
  return (
    <Dialog open={!!value} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>臨時密碼</DialogTitle>
          <DialogDescription>
            只會顯示這一次。請用安全的方式交給 {value?.user}，並請對方登入後到設定頁變更密碼。對方原本的登入已全部失效。
          </DialogDescription>
        </DialogHeader>
        {value && (
          <div className="flex flex-col gap-3">
            <div className="flex gap-2">
              <code className="bg-muted flex-1 rounded p-2 text-sm break-all" data-testid="temp-password">
                {value.password}
              </code>
              <Button
                variant="outline"
                size="icon-sm"
                aria-label="複製臨時密碼"
                onClick={() => navigator.clipboard?.writeText(value.password).then(() => toast.success('已複製'))}
              >
                <Copy />
              </Button>
            </div>
            <Button onClick={onClose}>完成</Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  )
}

export function AdminUsersPage() {
  useDocumentTitle('使用者管理')
  const me = useAuth((s) => s.user)
  const { params, update } = useListParams({ pageSize: 20, filters: ['role', 'is_active'] })
  const query = {
    q: params.q,
    role: params.role as string | undefined,
    is_active: params.is_active as string | undefined,
    page: params.page,
    page_size: params.pageSize,
  }
  const users = useAdminUsers(query)
  const updateUser = useUpdateUser()
  const reset = useResetPassword()
  const [confirmReset, setConfirmReset] = useState<AdminUser | null>(null)
  const [temp, setTemp] = useState<{ user: string; password: string } | null>(null)

  const columns: ColumnDef<AdminUser>[] = [
    {
      id: 'username',
      header: '帳號',
      cell: ({ row: { original: u } }) => (
        <div className="flex flex-col">
          <span className="font-medium">
            {u.username}
            {u.id === me?.id && <span className="text-muted-foreground ml-1 text-xs">（你）</span>}
          </span>
          <span className="text-muted-foreground text-xs">{[u.name !== u.username && u.name, u.email].filter(Boolean).join(' · ')}</span>
        </div>
      ),
    },
    {
      id: 'role',
      header: '角色',
      cell: ({ row: { original: u } }) => (
        <Select
          value={u.role}
          disabled={u.id === me?.id || updateUser.isPending}
          onValueChange={(role) => updateUser.mutate({ id: u.id, role: role as AdminUser['role'] })}
        >
          <SelectTrigger className="h-8 w-28" aria-label={`${u.username} 的角色`}>
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {ROLES.map((r) => (
              <SelectItem key={r} value={r}>
                {ROLE_LABELS[r]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ),
    },
    {
      id: 'is_active',
      header: '啟用',
      cell: ({ row: { original: u } }) => (
        <Switch
          checked={u.is_active}
          disabled={u.id === me?.id || updateUser.isPending}
          aria-label={`${u.username} ${u.is_active ? '停用' : '啟用'}`}
          onCheckedChange={(is_active) => updateUser.mutate({ id: u.id, is_active })}
        />
      ),
    },
    {
      id: 'usage',
      header: '自選股 / webhook',
      cell: ({ row: { original: u } }) => (
        <span className="text-muted-foreground tabular-nums">
          {u.watchlist_count} / {u.webhook_count}
        </span>
      ),
    },
    { id: 'last_login_at', header: '最近登入', cell: ({ row }) => (row.original.last_login_at ? formatDateTime(row.original.last_login_at) : '—') },
    { id: 'created_at', header: '註冊時間', cell: ({ row }) => (row.original.created_at ? formatDateTime(row.original.created_at) : '—') },
    {
      id: 'actions',
      header: () => <span className="sr-only">操作</span>,
      cell: ({ row: { original: u } }) =>
        u.id === me?.id ? null : (
          <Button variant="ghost" size="sm" onClick={() => setConfirmReset(u)}>
            <KeyRound /> 重設密碼
          </Button>
        ),
    },
  ]

  return (
    <>
      <PageHeader title="使用者管理" description="停用帳號或重設密碼會讓該使用者既有的登入立即失效；不能停用或降級自己" />
      <DataTable
        tableId="admin-users"
        columns={columns}
        data={users.data?.items}
        total={users.data?.total ?? 0}
        params={params}
        onParamsChange={update}
        getRowId={(u) => u.id}
        isLoading={users.isLoading}
        isFetching={users.isFetching}
        error={users.error}
        onRetry={() => users.refetch()}
        toolbar={() => (
          <>
            <SearchBox value={params.q ?? ''} onChange={(q) => update({ q })} placeholder="帳號、名稱或 Email" label="搜尋使用者" />
            <Select value={(params.role as string) ?? ALL} onValueChange={(v) => update({ role: v === ALL ? undefined : v })}>
              <SelectTrigger className="w-28" aria-label="角色篩選">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>全部角色</SelectItem>
                {ROLES.map((r) => (
                  <SelectItem key={r} value={r}>
                    {ROLE_LABELS[r]}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={(params.is_active as string) ?? ALL} onValueChange={(v) => update({ is_active: v === ALL ? undefined : v })}>
              <SelectTrigger className="w-28" aria-label="狀態篩選">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value={ALL}>全部狀態</SelectItem>
                <SelectItem value="true">啟用中</SelectItem>
                <SelectItem value="false">已停用</SelectItem>
              </SelectContent>
            </Select>
          </>
        )}
      />
      {users.data && users.data.items.some((u) => !u.is_active) && (
        <p className="text-muted-foreground text-xs">
          <Badge variant="secondary">已停用</Badge> 的帳號無法登入，自選股與 webhook 保留但不會收到通知
        </p>
      )}
      <ConfirmDialog
        open={!!confirmReset}
        onOpenChange={(o) => !o && setConfirmReset(null)}
        title={`重設 ${confirmReset?.username ?? ''} 的密碼？`}
        description="會產生一組臨時密碼，對方原本的登入全部失效。"
        confirmText="重設"
        destructive
        onConfirm={() => {
          const u = confirmReset
          setConfirmReset(null)
          if (!u) return
          reset.mutate(
            { id: u.id },
            { onSuccess: (r) => r.temporary_password && setTemp({ user: u.username, password: r.temporary_password }) },
          )
        }}
      />
      <TempPasswordDialog value={temp} onClose={() => setTemp(null)} />
    </>
  )
}
