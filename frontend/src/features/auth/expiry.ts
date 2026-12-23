/**
 * 登入到期：依登入回應的 expires_in 記錄到期時間（store.expiresAt），
 * 快到期時提示一次，到期時自動登出，避免操作到一半才收到 401。
 */
import { useEffect } from 'react'
import { toast } from 'sonner'

import { useAuth } from './store'

export const EXPIRY_WARNING_MS = 5 * 60_000
const MAX_TIMEOUT = 2 ** 31 - 1 // setTimeout 上限約 24.8 天

export function useSessionExpiry() {
  const token = useAuth((s) => s.token)
  const expiresAt = useAuth((s) => s.expiresAt)
  const clear = useAuth((s) => s.clear)

  useEffect(() => {
    if (!token || !expiresAt) return
    const left = expiresAt - Date.now()
    if (left <= 0) {
      clear()
      toast.warning('登入已過期，請重新登入')
      return
    }
    const timers: ReturnType<typeof setTimeout>[] = []
    if (left > EXPIRY_WARNING_MS && left - EXPIRY_WARNING_MS < MAX_TIMEOUT) {
      timers.push(setTimeout(() => toast.info('登入將在 5 分鐘後過期，請儲存進行中的操作'), left - EXPIRY_WARNING_MS))
    }
    if (left < MAX_TIMEOUT) {
      timers.push(
        setTimeout(() => {
          clear()
          toast.warning('登入已過期，請重新登入')
        }, left),
      )
    }
    return () => timers.forEach(clearTimeout)
  }, [token, expiresAt, clear])
}
