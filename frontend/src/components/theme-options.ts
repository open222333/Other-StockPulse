/** 主題選項（頂欄選單、⌘K、設定頁共用） */
import { Monitor, Moon, Sun, type LucideIcon } from 'lucide-react'

import type { Theme } from './theme-provider'

export const THEME_OPTIONS: { value: Theme; label: string; icon: LucideIcon }[] = [
  { value: 'light', label: '淺色', icon: Sun },
  { value: 'dark', label: '深色', icon: Moon },
  { value: 'system', label: '跟隨系統', icon: Monitor },
]
