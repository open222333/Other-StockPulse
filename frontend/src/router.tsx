/**
 * 路由：handle.crumb 會顯示在頂欄麵包屑。新增頁面時同步更新 config/nav.ts。
 *
 * 三區：
 * - <RequireAuth allowGuest />       公開頁，未登入可瀏覽（訪客模式 VITE_GUEST_MODE=true 時）
 * - <RequireAuth />                  需登入，未登入導向登入頁
 * - <RequireRole roles={['admin']} /> 管理員；未登入導向登入頁，一般會員顯示 403（後端也會擋）
 *
 * 個股頁網址 /stocks/{symbol} 已定案（PFT 會連過來），不可再改。
 * 頁面以 lazy 載入（各自拆成獨立 chunk）。
 */
import { createBrowserRouter, Navigate, type RouteObject } from 'react-router'

import { AppLayout } from '@/components/layout/app-layout'
import { PageLoader } from '@/components/common/states'
import { RequireAuth, RequireRole } from '@/features/auth/guard'
import { NotFoundPage, RouteErrorPage } from '@/pages/errors'
import { LoginPage } from '@/pages/login'
import { RegisterPage } from '@/pages/register'

export const routes: RouteObject[] = [
  { path: '/login', element: <LoginPage /> },
  { path: '/register', element: <RegisterPage /> },
  {
    path: '/',
    element: <AppLayout />,
    errorElement: <RouteErrorPage />,
    hydrateFallbackElement: <PageLoader />,
    children: [
      {
        element: <RequireAuth allowGuest />,
        children: [
          {
            index: true,
            lazy: () => import('@/pages/market').then((m) => ({ Component: m.MarketPage })),
            handle: { crumb: '市場動態' },
          },
          // 舊網址相容
          { path: 'dashboard', element: <Navigate to="/" replace /> },
          {
            path: 'stocks',
            handle: { crumb: '股票' },
            children: [
              { index: true, lazy: () => import('@/pages/stocks').then((m) => ({ Component: m.StocksPage })) },
              {
                path: ':symbol',
                lazy: () => import('@/pages/stock-detail').then((m) => ({ Component: m.StockDetailPage })),
                handle: { crumb: '個股' },
              },
            ],
          },
          {
            path: 'institutional',
            lazy: () => import('@/pages/institutional').then((m) => ({ Component: m.InstitutionalPage })),
            handle: { crumb: '法人籌碼' },
          },
          {
            path: 'calendar',
            lazy: () => import('@/pages/calendar').then((m) => ({ Component: m.CalendarPage })),
            handle: { crumb: '除權息' },
          },
          {
            path: 'announcements',
            lazy: () => import('@/pages/news').then((m) => ({ Component: m.AnnouncementsPage })),
            handle: { crumb: '重大訊息' },
          },
          {
            path: 'news',
            lazy: () => import('@/pages/news').then((m) => ({ Component: m.NewsPage })),
            handle: { crumb: '新聞' },
          },
          { path: '*', element: <NotFoundPage />, handle: { crumb: '找不到頁面' } },
        ],
      },
      {
        element: <RequireAuth />,
        children: [
          {
            path: 'watchlist',
            lazy: () => import('@/pages/watchlist').then((m) => ({ Component: m.WatchlistPage })),
            handle: { crumb: '自選股' },
          },
          {
            path: 'notifications',
            lazy: () => import('@/pages/notifications').then((m) => ({ Component: m.NotificationsPage })),
            handle: { crumb: '追蹤通知' },
          },
          {
            path: 'settings',
            lazy: () => import('@/pages/settings').then((m) => ({ Component: m.SettingsPage })),
            handle: { crumb: '設定' },
          },
        ],
      },
      {
        path: 'admin',
        element: <RequireRole roles={['admin']} />,
        handle: { crumb: '管理' },
        children: [
          { index: true, element: <Navigate to="/admin/crawlers" replace /> },
          {
            path: 'crawlers',
            lazy: () => import('@/pages/admin/crawlers').then((m) => ({ Component: m.CrawlersPage })),
            handle: { crumb: '爬蟲狀態' },
          },
          {
            path: 'inbound',
            lazy: () => import('@/pages/admin/inbound').then((m) => ({ Component: m.InboundPage })),
            handle: { crumb: '外部推送' },
          },
          {
            path: 'users',
            lazy: () => import('@/pages/admin/users').then((m) => ({ Component: m.AdminUsersPage })),
            handle: { crumb: '使用者' },
          },
        ],
      },
    ],
  },
]

export const createRouter = () => createBrowserRouter(routes)
