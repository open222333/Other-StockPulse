import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router'
import { z } from 'zod'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { env } from '@/config/env'
import { register } from '@/features/auth/api'
import { loginPath } from '@/features/auth/session'
import { useAuth } from '@/features/auth/store'
import { useDocumentTitle } from '@/hooks/use-document-title'
import { errorMessage } from '@/lib/query'

import { safeRedirect } from './login'

// 與後端 RegisterIn 一致
const schema = z
  .object({
    username: z
      .string()
      .trim()
      .regex(/^[A-Za-z0-9_.-]{3,32}$/, '3–32 字元：英數字、底線、點、減號'),
    name: z.string().trim().max(100, '最多 100 字'),
    email: z.union([z.literal(''), z.string().trim().email('Email 格式不正確')]),
    password: z.string().min(8, '至少 8 個字元').max(256),
    confirm: z.string(),
  })
  .refine((v) => v.password === v.confirm, { path: ['confirm'], message: '兩次輸入的密碼不一致' })

type Values = z.infer<typeof schema>

const FIELDS: { name: keyof Values; label: string; type?: string; autoComplete: string; hint?: string }[] = [
  { name: 'username', label: '帳號', autoComplete: 'username', hint: '登入用，3–32 字元英數字' },
  { name: 'name', label: '顯示名稱（選填）', autoComplete: 'nickname' },
  { name: 'email', label: 'Email（選填）', type: 'email', autoComplete: 'email', hint: '也可用 Email 登入' },
  { name: 'password', label: '密碼', type: 'password', autoComplete: 'new-password', hint: '至少 8 個字元' },
  { name: 'confirm', label: '確認密碼', type: 'password', autoComplete: 'new-password' },
]

export function RegisterPage() {
  useDocumentTitle('註冊')
  const [sp] = useSearchParams()
  const navigate = useNavigate()
  const token = useAuth((s) => s.token)
  const setSession = useAuth((s) => s.setSession)
  const redirect = safeRedirect(sp.get('redirect'))
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { username: '', name: '', email: '', password: '', confirm: '' },
  })
  const mutation = useMutation({
    meta: { silent: true },
    mutationFn: ({ confirm: _confirm, ...v }: Values) => register(v),
    onSuccess: (session) => {
      setSession(session)
      navigate(redirect, { replace: true })
    },
  })

  if (token) return <Navigate to={redirect} replace />
  const errors = form.formState.errors

  return (
    <div className="bg-muted/40 flex min-h-full items-center justify-center p-4">
      <Card className="w-full max-w-sm">
        <CardHeader>
          <CardTitle className="text-xl">註冊 {env.appName}</CardTitle>
          <CardDescription>註冊後可使用自選股與追蹤通知</CardDescription>
        </CardHeader>
        <CardContent>
          <form className="flex flex-col gap-4" onSubmit={form.handleSubmit((v) => mutation.mutate(v))} noValidate>
            {FIELDS.map((f) => (
              <div key={f.name} className="flex flex-col gap-2">
                <Label htmlFor={f.name}>{f.label}</Label>
                <Input
                  id={f.name}
                  type={f.type ?? 'text'}
                  autoComplete={f.autoComplete}
                  aria-invalid={!!errors[f.name]}
                  {...form.register(f.name)}
                />
                {errors[f.name] ? (
                  <p className="text-destructive text-xs">{errors[f.name]?.message}</p>
                ) : (
                  f.hint && <p className="text-muted-foreground text-xs">{f.hint}</p>
                )}
              </div>
            ))}
            {mutation.error && (
              <p role="alert" className="text-destructive text-sm">
                {errorMessage(mutation.error)}
              </p>
            )}
            <Button type="submit" disabled={mutation.isPending}>
              {mutation.isPending && <Loader2 className="animate-spin" />}
              註冊
            </Button>
            <p className="text-muted-foreground text-center text-sm">
              已有帳號？
              <Link to={loginPath(redirect)} className="text-foreground ml-1 underline-offset-4 hover:underline">
                登入
              </Link>
            </p>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
