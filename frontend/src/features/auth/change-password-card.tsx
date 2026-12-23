import { zodResolver } from '@hookform/resolvers/zod'
import { useMutation } from '@tanstack/react-query'
import { Loader2 } from 'lucide-react'
import { useForm } from 'react-hook-form'
import { toast } from 'sonner'
import { z } from 'zod'

import { Button } from '@/components/ui/button'
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { errorMessage } from '@/lib/query'

import { changePassword } from './api'
import { useAuth } from './store'

const schema = z
  .object({
    current: z.string().min(1, '請輸入目前密碼'),
    next: z.string().min(8, '至少 8 個字元').max(256),
    confirm: z.string(),
  })
  .refine((v) => v.next === v.confirm, { path: ['confirm'], message: '兩次輸入的新密碼不一致' })
  .refine((v) => v.next !== v.current, { path: ['next'], message: '新密碼不可與目前密碼相同' })

type Values = z.infer<typeof schema>

const FIELDS: { name: keyof Values; label: string; autoComplete: string }[] = [
  { name: 'current', label: '目前密碼', autoComplete: 'current-password' },
  { name: 'next', label: '新密碼', autoComplete: 'new-password' },
  { name: 'confirm', label: '再輸入一次新密碼', autoComplete: 'new-password' },
]

/** 變更密碼：成功後以後端回傳的新 token 取代目前 token（其他裝置的登入全部失效） */
export function ChangePasswordCard() {
  const setSession = useAuth((s) => s.setSession)
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: { current: '', next: '', confirm: '' } })
  const mutation = useMutation({
    meta: { silent: true },
    mutationFn: (v: Values) => changePassword(v.current, v.next),
    onSuccess: (session) => {
      setSession(session)
      form.reset()
      toast.success('密碼已更新，其他裝置的登入已登出')
    },
  })
  const errors = form.formState.errors
  return (
    <Card>
      <CardHeader>
        <CardTitle>變更密碼</CardTitle>
        <CardDescription>變更後其他裝置需要重新登入，這個裝置保持登入</CardDescription>
      </CardHeader>
      <CardContent>
        <form className="flex flex-col gap-3" onSubmit={form.handleSubmit((v) => mutation.mutate(v))} noValidate>
          {FIELDS.map((f) => (
            <div key={f.name} className="flex flex-col gap-2">
              <Label htmlFor={`pw-${f.name}`}>{f.label}</Label>
              <Input
                id={`pw-${f.name}`}
                type="password"
                autoComplete={f.autoComplete}
                aria-invalid={!!errors[f.name]}
                {...form.register(f.name)}
              />
              {errors[f.name] && <p className="text-destructive text-xs">{errors[f.name]?.message}</p>}
            </div>
          ))}
          {mutation.error && (
            <p role="alert" className="text-destructive text-sm">
              {errorMessage(mutation.error)}
            </p>
          )}
          <Button type="submit" className="self-start" disabled={mutation.isPending}>
            {mutation.isPending && <Loader2 className="animate-spin" />}
            更新密碼
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}
