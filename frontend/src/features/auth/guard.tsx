/**
 * 登入閘門：
 * - <RequireAuth />            需登入，未登入導向登入頁（帶回原網址）
 * - <RequireAuth allowGuest /> 訪客模式（VITE_GUEST_MODE=true）時不登入也可瀏覽；關閉時同 <RequireAuth />
 * - <RequireRole roles={['admin']} /> 需登入且角色符合；未登入導向登入頁，角色不符顯示 403（後端也會擋）
 */
import { Navigate, Outlet, useLocation } from 'react-router'

import type { User } from '@/api/types'
import { env } from '@/config/env'
import { ForbiddenPage } from '@/pages/errors'

import { loginPath } from './session'
import { hasRole, useAuth } from './store'

export function RequireAuth({ allowGuest = false }: { allowGuest?: boolean }) {
  const token = useAuth((s) => s.token)
  const location = useLocation()
  if (token || (allowGuest && env.guestMode)) return <Outlet />
  return <Navigate to={loginPath(location.pathname + location.search)} replace />
}

export function RequireRole({ roles }: { roles: User['role'][] }) {
  const token = useAuth((s) => s.token)
  const user = useAuth((s) => s.user)
  const location = useLocation()
  if (!token) return <Navigate to={loginPath(location.pathname + location.search)} replace />
  if (!hasRole(user, ...roles)) return <ForbiddenPage />
  return <Outlet />
}
