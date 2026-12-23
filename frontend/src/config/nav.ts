/** 側欄導覽設定：新增頁面 → 在 router.tsx 加路由、在這裡加項目 */
import {
  Bell,
  Building2,
  CalendarDays,
  Megaphone,
  Newspaper,
  Radar,
  Settings,
  Star,
  TrendingUp,
  UserCog,
  Users,
  Webhook,
  type LucideIcon,
} from 'lucide-react'

import type { User } from '@/api/types'

export interface NavItem {
  title: string
  url: string
  icon: LucideIcon
  /** 限定角色才顯示（不設 = 全部；設了之後訪客也看不到） */
  roles?: User['role'][]
  /**
   * 需登入才能進入（router.tsx 中放在 <RequireAuth /> 底下的頁面）。
   * 訪客模式下仍會顯示在選單，帶鎖頭圖示，點擊後導向登入頁。
   */
  auth?: boolean
}

export interface NavGroup {
  label: string
  items: NavItem[]
}

export const NAV: NavGroup[] = [
  {
    label: '市場',
    items: [
      { title: '市場動態', url: '/', icon: TrendingUp },
      { title: '股票', url: '/stocks', icon: Building2 },
      { title: '法人籌碼', url: '/institutional', icon: Users },
      { title: '除權息', url: '/calendar', icon: CalendarDays },
      { title: '重大訊息', url: '/announcements', icon: Megaphone },
      { title: '新聞', url: '/news', icon: Newspaper },
    ],
  },
  {
    label: '會員',
    items: [
      { title: '自選股', url: '/watchlist', icon: Star, auth: true },
      { title: '追蹤通知', url: '/notifications', icon: Bell, auth: true },
    ],
  },
  {
    label: '管理',
    items: [
      { title: '爬蟲狀態', url: '/admin/crawlers', icon: Radar, roles: ['admin'] },
      { title: '外部推送', url: '/admin/inbound', icon: Webhook, roles: ['admin'] },
      { title: '使用者', url: '/admin/users', icon: UserCog, roles: ['admin'] },
    ],
  },
  {
    label: '帳號',
    items: [{ title: '設定', url: '/settings', icon: Settings, auth: true }],
  },
]

export const ROLE_LABELS: Record<User['role'], string> = { admin: '管理員', operator: '維運', viewer: '會員' }

/** 依登入狀態與角色過濾選單；回傳的 locked = 需登入（訪客看得到但點了會去登入） */
export function visibleNav(role: User['role'] | undefined, isGuest: boolean) {
  return NAV.map((group) => ({
    ...group,
    items: group.items
      .filter((i) => !i.roles || (role && i.roles.includes(role)))
      .map((i) => ({ ...i, locked: isGuest && !!i.auth })),
  })).filter((g) => g.items.length > 0)
}
