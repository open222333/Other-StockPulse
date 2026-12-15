import { useEffect, useState } from 'react'

import { Input } from '@/components/ui/input'
import { useDebouncedValue } from '@/hooks/use-debounce'
import { cn } from '@/lib/utils'

/** 搜尋框：輸入停頓 300ms 後才呼叫 onChange（通常寫回網址 ?q=） */
export function SearchBox({ value, onChange, placeholder, label = '搜尋', className }: {
  value: string
  onChange: (v: string) => void
  placeholder: string
  label?: string
  className?: string
}) {
  const [q, setQ] = useState(value)
  const debounced = useDebouncedValue(q, 300)
  useEffect(() => {
    if (debounced !== value) onChange(debounced)
  }, [debounced]) // eslint-disable-line react-hooks/exhaustive-deps -- 只在輸入停頓後觸發
  return <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={placeholder} aria-label={label} className={cn('w-64', className)} />
}
