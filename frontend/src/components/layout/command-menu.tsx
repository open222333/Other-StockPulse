import { Building2, Lock, LogIn, LogOut, Monitor, Moon, Sun } from 'lucide-react'
import { useState } from 'react'
import { useLocation, useNavigate } from 'react-router'

import { useTheme } from '@/components/theme-provider'
import { CommandDialog, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { visibleNav } from '@/config/nav'
import { loginPath, useLogout, useSession } from '@/features/auth/session'
import { useStocks } from '@/features/market/api'
import { MARKET_LABELS } from '@/features/market/types'
import { useDebouncedValue } from '@/hooks/use-debounce'

export function CommandMenu({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const navigate = useNavigate()
  const { setTheme } = useTheme()
  const location = useLocation()
  const { user, isGuest } = useSession()
  const logout = useLogout()
  const [search, setSearch] = useState('')
  const q = useDebouncedValue(search.trim(), 200)
  const stocks = useStocks({ q, page_size: 8 }, open && q.length > 0)
  const close = (o: boolean) => {
    if (!o) setSearch('')
    onOpenChange(o)
  }
  const run = (fn: () => void) => () => {
    close(false)
    fn()
  }
  return (
    <CommandDialog open={open} onOpenChange={close} title="搜尋" description="搜尋股票、前往頁面或執行指令">
      <CommandInput placeholder="股票代號或名稱、頁面、指令…" value={search} onValueChange={setSearch} />
      <CommandList>
        <CommandEmpty>{stocks.isFetching ? '搜尋中…' : '找不到符合的項目'}</CommandEmpty>
        {q && !!stocks.data?.items.length && (
          <CommandGroup heading="股票">
            {stocks.data.items.map((s) => (
              <CommandItem
                key={s.symbol}
                // value 含輸入字串，避免被 cmdk 的模糊比對濾掉（後端已比對過）
                value={`${q} ${s.symbol} ${s.short_name} ${s.name}`}
                onSelect={run(() => navigate(`/stocks/${s.symbol}`))}
              >
                <Building2 />
                <span className="font-medium tabular-nums">{s.symbol}</span> {s.short_name}
                <span className="text-muted-foreground ml-auto text-xs">{MARKET_LABELS[s.market]}</span>
              </CommandItem>
            ))}
          </CommandGroup>
        )}
        {visibleNav(user?.role, isGuest).map((g) => (
          <CommandGroup key={g.label} heading={g.label}>
            {g.items.map((i) => (
              <CommandItem
                key={i.url}
                value={`${i.title} ${i.url}`}
                onSelect={run(() => navigate(i.locked ? loginPath(i.url) : i.url))}
              >
                <i.icon /> {i.title}
                {i.locked && <Lock className="ml-auto opacity-60" />}
              </CommandItem>
            ))}
          </CommandGroup>
        ))}
        <CommandGroup heading="主題">
          <CommandItem onSelect={run(() => setTheme('light'))}>
            <Sun /> 淺色
          </CommandItem>
          <CommandItem onSelect={run(() => setTheme('dark'))}>
            <Moon /> 深色
          </CommandItem>
          <CommandItem onSelect={run(() => setTheme('system'))}>
            <Monitor /> 跟隨系統
          </CommandItem>
        </CommandGroup>
        <CommandGroup heading="帳號">
          {isGuest ? (
            <CommandItem onSelect={run(() => navigate(loginPath(location.pathname + location.search)))}>
              <LogIn /> 登入
            </CommandItem>
          ) : (
            <CommandItem onSelect={run(logout)}>
              <LogOut /> 登出
            </CommandItem>
          )}
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  )
}
