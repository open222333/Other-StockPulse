import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it } from 'vitest'

import { env } from '@/config/env'
import { useAuth } from '@/features/auth/store'
import { renderApp } from '@/test/render'

const signIn = async (username = 'admin', password = 'admin') => {
  // mock API 的測試帳號（只存在 src/api/mock/db.ts，登入頁不顯示也不預填）
  await userEvent.type(await screen.findByLabelText('帳號或 Email'), username)
  await userEvent.type(screen.getByLabelText('密碼'), password)
  await userEvent.click(screen.getByRole('button', { name: '登入' }))
}

describe('public pages (guest mode)', () => {
  it('shows market overview with disclaimer, lock on login-only items, no admin nav', async () => {
    renderApp('/')
    expect(await screen.findByRole('heading', { name: '市場動態' }, { timeout: 8000 })).toBeInTheDocument()
    expect(await screen.findByText('漲幅排行')).toBeInTheDocument()
    expect(screen.getByText(/不構成任何投資建議/)).toBeInTheDocument()
    expect(screen.getAllByLabelText('需登入').length).toBeGreaterThan(0)
    expect(screen.queryByText('爬蟲狀態')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: '登入' })).toHaveAttribute('href', '/login')
  }, 15_000)

  it('opens a stock page at /stocks/{symbol}', async () => {
    renderApp('/stocks/2330')
    expect(await screen.findByRole('heading', { name: '2330 台積電' }, { timeout: 8000 })).toBeInTheDocument()
    expect(screen.getByText(/上市 · 半導體業/)).toBeInTheDocument()
    expect(await screen.findByText('收盤價走勢')).toBeInTheDocument()
    expect(await screen.findByText('本公司董事會決議股利分派')).toBeInTheDocument()
    await waitFor(() => expect(document.title).toBe('2330 台積電｜StockPulse'))
  }, 15_000)

  it('shows not found for unknown stock', async () => {
    renderApp('/stocks/9999')
    expect(await screen.findByText('找不到股票 9999', undefined, { timeout: 8000 })).toBeInTheDocument()
  })

  it('searches the stock list and navigates on row click', async () => {
    const { router } = renderApp('/stocks')
    const table = await screen.findByRole('table', undefined, { timeout: 8000 })
    await waitFor(() => expect(within(table).getByText('台積電')).toBeInTheDocument())
    await userEvent.type(screen.getByLabelText('搜尋股票'), '環球')
    await waitFor(() => expect(router.state.location.search).toBe('?q=%E7%92%B0%E7%90%83'))
    await waitFor(() => expect(within(table).queryByText('台積電')).not.toBeInTheDocument())
    await userEvent.click(within(table).getByText('環球晶'))
    await waitFor(() => expect(router.state.location.pathname).toBe('/stocks/6488'))
  })

  it('lists institutional trades sorted by total', async () => {
    renderApp('/institutional')
    const table = await screen.findByRole('table', undefined, { timeout: 8000 })
    await waitFor(() => expect(within(table).getAllByRole('row').length).toBe(10)) // 表頭 + 9 檔
  })

  it('redirects protected pages to login and back', async () => {
    const { router } = renderApp('/settings')
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(await screen.findByRole('link', { name: '先以訪客身分瀏覽' })).toBeInTheDocument()
    await signIn()
    await waitFor(() => expect(router.state.location.pathname).toBe('/settings'))
    expect(await screen.findByText('個人資訊')).toBeInTheDocument()
    expect(screen.getAllByText('管理員').length).toBeGreaterThan(0)
  })
})

describe('admin area', () => {
  it('sends guests to login, then shows crawler status to admins', async () => {
    const { router } = renderApp('/admin/crawlers')
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    await signIn()
    await waitFor(() => expect(router.state.location.pathname).toBe('/admin/crawlers'))
    expect((await screen.findAllByText('每日收盤價', undefined, { timeout: 8000 })).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/HTTP 503/).length).toBeGreaterThan(0)
  }, 15_000)

  it('blocks non-admin members with 403', async () => {
    renderApp('/login?redirect=%2Fadmin%2Finbound')
    await signIn('viewer', 'viewer')
    expect(await screen.findByText('沒有權限')).toBeInTheDocument()
    expect(screen.queryByText('外部推送', { selector: 'a span' })).not.toBeInTheDocument()
  })

  it('creates an inbound source and shows the secret once', async () => {
    renderApp('/login?redirect=%2Fadmin%2Finbound')
    await signIn()
    await userEvent.click(await screen.findByRole('button', { name: /新增來源/ }, { timeout: 8000 }))
    await userEvent.type(screen.getByLabelText('名稱'), 'my-crawler')
    await userEvent.click(screen.getByRole('button', { name: '建立' }))
    expect((await screen.findByTestId('secret')).textContent).toMatch(/^whsec_/)
    await userEvent.click(screen.getByRole('button', { name: '我已保存' }))
    expect(await screen.findByText('my-crawler')).toBeInTheDocument()
    expect(screen.queryByTestId('secret')).not.toBeInTheDocument()
  }, 15_000)
})

describe('member: watchlist & notifications', () => {
  it('asks guests to log in from the stock page, then adds to watchlist', async () => {
    const { router } = renderApp('/stocks/6488')
    await userEvent.click(await screen.findByRole('button', { name: '登入以加入自選股' }, { timeout: 8000 }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    await signIn('viewer', 'viewer')
    await waitFor(() => expect(router.state.location.pathname).toBe('/stocks/6488'))
    const add = await screen.findByRole('button', { name: '加入自選股' }, { timeout: 8000 })
    await userEvent.click(add)
    expect(await screen.findByRole('button', { name: '已加入自選股' })).toHaveAttribute('aria-pressed', 'true')
  }, 20_000)

  it('lists, reorders and removes watchlist items', async () => {
    renderApp('/login?redirect=%2Fwatchlist')
    await signIn('viewer', 'viewer')
    const table = await screen.findByRole('table', undefined, { timeout: 8000 })
    const symbols = () => within(table).getAllByRole('row').slice(1).map((r) => r.querySelector('a')?.textContent ?? '')
    await waitFor(() => expect(symbols()).toEqual(['2330台積電上市', '2317鴻海上市']))
    await userEvent.click(screen.getByRole('button', { name: '2317 上移' }))
    await waitFor(() => expect(symbols()[0]).toMatch(/^2317/))
    await userEvent.click(screen.getByRole('button', { name: '移除 2330' }))
    await waitFor(() => expect(symbols()).toEqual(['2317鴻海上市']))
  }, 15_000)

  it('redirects guests away from member pages', async () => {
    const { router } = renderApp('/notifications')
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
  })

  it('creates a webhook, shows the secret once, and sends a test', async () => {
    renderApp('/login?redirect=%2Fnotifications')
    await signIn('viewer', 'viewer')
    await userEvent.click(await screen.findByRole('button', { name: /新增 webhook/ }, { timeout: 8000 }))
    await userEvent.type(screen.getByLabelText('網址'), 'https://hooks.example.com/sp')
    await userEvent.click(await screen.findByRole('checkbox', { name: 'announcement.created' }))
    await userEvent.click(screen.getByRole('button', { name: '建立' }))
    expect((await screen.findByTestId('secret')).textContent).toMatch(/^whsec_/)
    await userEvent.click(screen.getByRole('button', { name: '我已保存' }))
    expect(await screen.findByText('https://hooks.example.com/sp')).toBeInTheDocument()
    expect(screen.getByText(/事件：announcement.created/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: /送出測試/ }))
    await userEvent.click(screen.getByRole('button', { name: '送出紀錄' }))
    const log = await screen.findByRole('table')
    expect(await within(log).findByText('ping')).toBeInTheDocument()
    expect(within(log).getByText('成功')).toBeInTheDocument()
  }, 20_000)
})

describe('account', () => {
  it('changes the password from settings and keeps the session', async () => {
    renderApp('/login?redirect=%2Fsettings')
    await signIn('viewer', 'viewer')
    await screen.findByText('變更密碼', undefined, { timeout: 8000 })
    await userEvent.type(screen.getByLabelText('目前密碼'), 'wrong-one')
    await userEvent.type(screen.getByLabelText('新密碼'), 'viewer-new-pass')
    await userEvent.type(screen.getByLabelText('再輸入一次新密碼'), 'different')
    await userEvent.click(screen.getByRole('button', { name: '更新密碼' }))
    expect(await screen.findByText('兩次輸入的新密碼不一致')).toBeInTheDocument()
    await userEvent.clear(screen.getByLabelText('再輸入一次新密碼'))
    await userEvent.type(screen.getByLabelText('再輸入一次新密碼'), 'viewer-new-pass')
    await userEvent.click(screen.getByRole('button', { name: '更新密碼' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('目前密碼不正確')
    await userEvent.clear(screen.getByLabelText('目前密碼'))
    await userEvent.type(screen.getByLabelText('目前密碼'), 'viewer')
    await userEvent.click(screen.getByRole('button', { name: '更新密碼' }))
    await waitFor(() => expect(screen.getByLabelText('目前密碼')).toHaveValue(''))
    expect(useAuth.getState().token).toBeTruthy()
    expect(useAuth.getState().expiresAt).toBeGreaterThan(Date.now())
  }, 20_000)

  it('logs out when the stored session has already expired', async () => {
    localStorage.setItem(
      'stockpulse:auth',
      JSON.stringify({ state: { token: 'mock-token:viewer', user: null, expiresAt: Date.now() - 1000 }, version: 0 }),
    )
    await useAuth.persist.rehydrate()
    const { router } = renderApp('/watchlist')
    await waitFor(() => expect(router.state.location.pathname).toBe('/login'))
    expect(useAuth.getState().token).toBeNull()
  })
})

describe('admin: users', () => {
  it('lists users, changes a role, and resets a password', async () => {
    renderApp('/login?redirect=%2Fadmin%2Fusers')
    await signIn()
    await waitFor(() => expect(screen.getByRole('switch', { name: 'viewer 停用' })).toBeInTheDocument(), { timeout: 8000 })
    // 自己的角色、啟用狀態不能改
    expect(screen.getByRole('combobox', { name: 'admin 的角色' })).toBeDisabled()
    expect(screen.getByRole('switch', { name: 'admin 停用' })).toBeDisabled()
    await userEvent.click(screen.getByRole('switch', { name: 'viewer 停用' }))
    await waitFor(() => expect(screen.getByRole('switch', { name: 'viewer 啟用' })).not.toBeChecked())
    await userEvent.click(screen.getByRole('button', { name: /重設密碼/ }))
    await userEvent.click(await screen.findByRole('button', { name: '重設' }))
    expect((await screen.findByTestId('temp-password')).textContent).toMatch(/^tmp-/)
  }, 20_000)

  it('hides the users page from members', async () => {
    const { router } = renderApp('/login?redirect=%2Fadmin%2Fusers')
    await signIn('viewer', 'viewer')
    await waitFor(() => expect(router.state.location.pathname).not.toBe('/login'))
    expect(screen.queryByRole('link', { name: '使用者' })).not.toBeInTheDocument()
  })
})

describe('register', () => {
  it('validates and registers a new member', async () => {
    const { router } = renderApp('/register')
    await userEvent.type(await screen.findByLabelText('帳號'), 'ab')
    await userEvent.type(screen.getByLabelText('密碼'), 'short')
    await userEvent.type(screen.getByLabelText('確認密碼'), 'other')
    await userEvent.click(screen.getByRole('button', { name: '註冊' }))
    expect(await screen.findByText('3–32 字元：英數字、底線、點、減號')).toBeInTheDocument()
    expect(screen.getByText('至少 8 個字元')).toBeInTheDocument()

    await userEvent.clear(screen.getByLabelText('帳號'))
    await userEvent.type(screen.getByLabelText('帳號'), 'newbie')
    await userEvent.clear(screen.getByLabelText('密碼'))
    await userEvent.type(screen.getByLabelText('密碼'), 'password-123')
    await userEvent.clear(screen.getByLabelText('確認密碼'))
    await userEvent.type(screen.getByLabelText('確認密碼'), 'password-123')
    await userEvent.click(screen.getByRole('button', { name: '註冊' }))
    await waitFor(() => expect(router.state.location.pathname).toBe('/'))
  })
})

describe('guest mode off', () => {
  afterEach(() => {
    env.guestMode = true
  })

  it('redirects to login, signs in, and returns', async () => {
    env.guestMode = false
    const { router } = renderApp('/stocks?market=TPEX')
    expect(await screen.findByRole('button', { name: '登入' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/login')
    expect(screen.queryByRole('link', { name: '先以訪客身分瀏覽' })).not.toBeInTheDocument()
    await signIn()
    await waitFor(() => expect(router.state.location.pathname).toBe('/stocks'))
    expect(router.state.location.search).toBe('?market=TPEX')
    const table = await screen.findByRole('table')
    await waitFor(() => expect(within(table).getByText('環球晶')).toBeInTheDocument())
    expect(within(table).queryByText('台積電')).not.toBeInTheDocument()
  })
})

describe('auth', () => {
  it('shows login error for wrong password', async () => {
    renderApp('/login')
    expect(await screen.findByLabelText('帳號或 Email')).toHaveValue('') // 不預填帳密
    expect(screen.getByLabelText('密碼')).toHaveValue('')
    expect(screen.queryByText(/admin \/ admin/)).not.toBeInTheDocument()
    await userEvent.type(screen.getByLabelText('帳號或 Email'), 'admin')
    await userEvent.type(screen.getByLabelText('密碼'), 'wrong')
    await userEvent.click(screen.getByRole('button', { name: '登入' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('帳號或密碼錯誤')
  })

  it('renders 404 inside layout', async () => {
    localStorage.setItem('stockpulse:auth', JSON.stringify({ state: { token: 'mock-token:admin', user: null }, version: 0 }))
    const { useAuth } = await import('@/features/auth/store')
    await useAuth.persist.rehydrate()
    renderApp('/does-not-exist')
    expect(await screen.findByText('找不到頁面', { selector: 'h1' })).toBeInTheDocument()
  })
})
