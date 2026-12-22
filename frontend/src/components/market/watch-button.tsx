import { Loader2, Star } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { useLoginRedirect, useSession } from '@/features/auth/session'
import { useAddWatch, useRemoveWatch, useWatchlist } from '@/features/member/api'

/** 加入 / 移出自選股。訪客點擊時導向登入，登入後回到原頁。 */
export function WatchButton({ symbol }: { symbol: string }) {
  const { isGuest } = useSession()
  const toLogin = useLoginRedirect()
  const list = useWatchlist()
  const add = useAddWatch()
  const remove = useRemoveWatch()
  const watched = !!list.data?.some((i) => i.symbol === symbol)
  const busy = add.isPending || remove.isPending

  if (isGuest) {
    return (
      <Button variant="outline" onClick={() => toLogin()}>
        <Star /> 登入以加入自選股
      </Button>
    )
  }
  return (
    <Button
      variant={watched ? 'secondary' : 'outline'}
      aria-pressed={watched}
      disabled={list.isLoading || busy}
      onClick={() => (watched ? remove.mutate(symbol) : add.mutate(symbol))}
    >
      {busy ? <Loader2 className="animate-spin" /> : <Star className={watched ? 'fill-current text-amber-500' : undefined} />}
      {watched ? '已加入自選股' : '加入自選股'}
    </Button>
  )
}
