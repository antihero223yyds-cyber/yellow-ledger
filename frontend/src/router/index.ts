import { createRouter, createWebHistory } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useLedgerStore } from '../stores/ledger'
import { tokenStore } from '../api/token'

const routes: any[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('../views/Login.vue'),
    meta: { public: true, title: '登录' },
  },
  {
    path: '/register',
    name: 'register',
    component: () => import('../views/Register.vue'),
    meta: { public: true, title: '注册' },
  },
  {
    path: '/',
    component: () => import('../layouts/MainLayout.vue'),
    children: [
      { path: '', name: 'dashboard', component: () => import('../views/Dashboard.vue'), meta: { title: '首页' } },
      { path: 'smart-entry', name: 'smart-entry', component: () => import('../views/SmartEntry.vue'), meta: { title: '智能记账' } },
      { path: 'transactions', name: 'transactions', component: () => import('../views/Transactions.vue'), meta: { title: '账单管理' } },
      { path: 'transactions/:id', name: 'transaction-detail', component: () => import('../views/TransactionDetail.vue'), meta: { title: '账单详情' } },
      { path: 'statistics', name: 'statistics', component: () => import('../views/Statistics.vue'), meta: { title: '统计分析' } },
      { path: 'budgets', name: 'budgets', component: () => import('../views/Budgets.vue'), meta: { title: '预算管理' } },
      { path: 'assistant', name: 'assistant', component: () => import('../views/Assistant.vue'), meta: { title: 'AI 财务助手' } },
      { path: 'ledgers', name: 'ledgers', component: () => import('../views/Ledgers.vue'), meta: { title: '账本管理' } },
      { path: 'ledgers/:id/members', name: 'ledger-members', component: () => import('../views/Members.vue'), meta: { title: '成员管理' } },
      { path: 'ledgers/:id/categories', name: 'ledger-categories', component: () => import('../views/Categories.vue'), meta: { title: '分类管理' } },
      { path: 'profile', name: 'profile', component: () => import('../views/Profile.vue'), meta: { title: '个人中心' } },
      { path: 'admin', name: 'admin', component: () => import('../views/Admin.vue'), meta: { title: '管理后台', admin: true } },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

const router = createRouter({
  history: createWebHistory(),
  routes,
  scrollBehavior() {
    return { top: 0 }
  },
})

router.beforeEach(async (to) => {
  const title = (to.meta.title as string) || ''
  document.title = title ? `${title} · 小黄账` : '小黄账 · 智能记账'

  const auth = useAuthStore()
  const ledgerStore = useLedgerStore()

  const clearStaleAuth = () => {
    tokenStore.clear()
    auth.token = ''
    auth.user = null
    auth.loaded = false
    ledgerStore.reset()
  }

  if (to.meta.public) {
    // 只有在令牌确实有效（已通过 /auth/me 校验）时才从登录页跳回首页；
    // 否则停留在登录页，避免“坏令牌 -> 跳首页 -> 401 -> 回登录”的死循环。
    if (tokenStore.access) {
      if (!auth.loaded || !auth.user) {
        try {
          await auth.fetchMe()
        } catch {
          clearStaleAuth()
          return true
        }
      }
      if (auth.user) return { path: '/' }
      clearStaleAuth()
    }
    return true
  }

  if (!tokenStore.access) {
    return { path: '/login', query: to.fullPath !== '/' ? { redirect: to.fullPath } : {} }
  }

  if (!auth.loaded || !auth.user) {
    try {
      await auth.fetchMe()
      await ledgerStore.loadLedgers()
    } catch {
      // 令牌过期/无效且刷新失败：清理本地状态后回登录页，只发生一次，不再循环
      clearStaleAuth()
      return { path: '/login', query: { expired: '1' } }
    }
  }

  if (to.meta.admin && !auth.isAdmin) {
    return { path: '/' }
  }
  return true
})

export default router
