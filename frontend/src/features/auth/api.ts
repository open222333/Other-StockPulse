import { api } from '@/api/client'
import { toSession, toUser } from '@/api/adapters'
import type { Session, User } from '@/api/types'

export async function login(username: string, password: string): Promise<Session> {
  const raw = await api.post<Record<string, unknown>>('/auth/login', { username, password })
  return toSession(raw, username)
}

export async function fetchMe(): Promise<User> {
  return toUser(await api.get<Record<string, unknown>>('/auth/me'))
}

export interface RegisterInput {
  username: string
  password: string
  email?: string
  name?: string
}

/** 一般會員註冊（後端 role 固定 viewer），成功後直接登入 */
export async function register(input: RegisterInput): Promise<Session> {
  const raw = await api.post<Record<string, unknown>>('/auth/register', {
    ...input,
    email: input.email || undefined,
    name: input.name || undefined,
  })
  return toSession(raw, input.username)
}
