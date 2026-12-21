<template>
  <div class="shell">
    <!-- 桌面侧边栏 -->
    <aside class="sidebar hide-mobile">
      <router-link to="/" class="brand">
        <span class="brand-logo">账</span>
        <span class="brand-text">
          <strong>小黄账</strong>
          <small>Yellow Ledger</small>
        </span>
      </router-link>

      <div class="ledger-box">
        <div class="ledger-label">当前账本</div>
        <el-select
          v-if="ledgerStore.ledgers.length"
          :model-value="ledgerStore.currentId ?? undefined"
          placeholder="选择账本"
          class="ledger-select"
          @change="onSelectLedger"
        >
          <el-option v-for="l in ledgerStore.ledgers" :key="l.id" :label="l.name" :value="l.id">
            <span class="opt-name">{{ l.name }}</span>
            <span class="opt-role">{{ roleLabel(l.my_role) }}</span>
          </el-option>
        </el-select>
        <div v-else class="muted small">还没有账本</div>
        <div v-if="ledgerStore.current" class="ledger-meta">
          <span class="chip">{{ roleLabel(ledgerStore.myRole) }}</span>
          <span class="muted small">{{ ledgerStore.current.base_currency }} · {{ ledgerStore.isShared ? '共享账本' : '个人账本' }}</span>
        </div>
      </div>

      <nav class="nav">
        <router-link
          v-for="item in menu"
          :key="item.key"
          :to="item.path"
          class="nav-item"
          :class="{ active: isActive(item) }"
        >
          <el-icon :size="18"><component :is="item.icon" /></el-icon>
          <span>{{ item.label }}</span>
        </router-link>
      </nav>

      <div class="sidebar-foot">
        <div class="me">
          <span class="avatar">{{ initial }}</span>
          <div class="me-text">
            <div class="me-name">{{ auth.user?.username }}</div>
            <div class="muted small">{{ auth.isAdmin ? '平台管理员' : '记账用户' }}</div>
          </div>
        </div>
        <el-button text size="small" @click="doLogout">
          <el-icon><SwitchButton /></el-icon>
          <span>退出</span>
        </el-button>
      </div>
    </aside>

    <!-- 主区域 -->
    <div class="main">
      <header class="topbar">
        <div class="topbar-left">
          <span class="mobile-brand show-mobile">小黄账</span>
          <el-select
            v-if="ledgerStore.ledgers.length"
            :model-value="ledgerStore.currentId ?? undefined"
            size="small"
            class="show-mobile mobile-ledger"
            @change="onSelectLedger"
          >
            <el-option v-for="l in ledgerStore.ledgers" :key="l.id" :label="l.name" :value="l.id" />
          </el-select>
          <span class="crumb hide-mobile">{{ route.meta.title }}</span>
        </div>
        <div class="topbar-right">
          <el-popover v-model:visible="notifOpen" placement="bottom-end" :width="350" trigger="click" @show="loadNotifs">
            <template #reference>
              <button class="icon-btn" type="button" aria-label="通知">
                <el-badge :value="unread" :hidden="!unread" :max="99">
                  <el-icon :size="19"><Bell /></el-icon>
                </el-badge>
              </button>
            </template>
            <div class="notif-head">
              <strong>消息通知</strong>
              <el-button link type="primary" size="small" :disabled="!unread" @click="markAllRead">全部已读</el-button>
            </div>
            <div v-loading="notifLoading" class="notif-list">
              <div v-if="!notifs.length" class="empty-tip">暂无通知</div>
              <div
                v-for="n in notifs"
                :key="n.id"
                class="notif-item"
                :class="{ unread: !n.read }"
                @click="markRead(n)"
              >
                <div class="notif-title">
                  <span v-if="!n.read" class="dot unread-dot"></span>
                  {{ n.title }}
                </div>
                <div class="notif-content">{{ n.content }}</div>
                <div class="muted small">{{ fmtTime(n.created_at) }}</div>
              </div>
            </div>
          </el-popover>

          <el-dropdown trigger="click" @command="onUserCmd">
            <span class="user-chip">
              <span class="avatar">{{ initial }}</span>
              <span class="hide-mobile uname">{{ auth.user?.username }}</span>
            </span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="profile">
                  <el-icon><User /></el-icon>个人中心
                </el-dropdown-item>
                <el-dropdown-item v-if="auth.isAdmin" command="admin">
                  <el-icon><Setting /></el-icon>管理后台
                </el-dropdown-item>
                <el-dropdown-item divided command="logout">
                  <el-icon><SwitchButton /></el-icon>退出登录
                </el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </header>

      <main class="content">
        <router-view />
      </main>
    </div>

    <!-- 移动端底部导航 -->
    <nav class="bottom-nav show-mobile">
      <router-link
        v-for="item in mobileMenu"
        :key="item.key"
        :to="item.path"
        class="bn-item"
        :class="{ active: isActive(item) }"
      >
        <el-icon :size="20"><component :is="item.icon" /></el-icon>
        <span>{{ item.label }}</span>
      </router-link>
    </nav>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/http'
import { useAuthStore } from '../stores/auth'
import { useLedgerStore } from '../stores/ledger'
import { fmtTime, roleLabel } from '../utils/format'
import { showError } from '../utils/ui'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const ledgerStore = useLedgerStore()

const initial = computed(() => (auth.user?.username || '?').slice(0, 1).toUpperCase())

const menu = computed(() => {
  const items: any[] = [
    { key: 'dashboard', path: '/', label: '首页', icon: 'HomeFilled' },
    { key: 'smart-entry', path: '/smart-entry', label: '智能记账', icon: 'MagicStick' },
    { key: 'transactions', path: '/transactions', label: '账单管理', icon: 'Notebook' },
    { key: 'budgets', path: '/budgets', label: '预算管理', icon: 'Wallet' },
    { key: 'statistics', path: '/statistics', label: '统计分析', icon: 'PieChart' },
    { key: 'assistant', path: '/assistant', label: 'AI 财务助手', icon: 'ChatDotRound' },
    { key: 'ledgers', path: '/ledgers', label: '账本管理', icon: 'Collection' },
  ]
  if (ledgerStore.currentId) {
    items.push(
      { key: 'categories', path: `/ledgers/${ledgerStore.currentId}/categories`, label: '分类管理', icon: 'Menu' },
      { key: 'members', path: `/ledgers/${ledgerStore.currentId}/members`, label: '成员管理', icon: 'UserFilled' },
    )
  }
  items.push({ key: 'profile', path: '/profile', label: '个人中心', icon: 'User' })
  if (auth.isAdmin) {
    items.push({ key: 'admin', path: '/admin', label: '管理后台', icon: 'Setting' })
  }
  return items
})

const mobileMenu = [
  { key: 'dashboard', path: '/', label: '首页', icon: 'HomeFilled' },
  { key: 'smart-entry', path: '/smart-entry', label: '智能记账', icon: 'MagicStick' },
  { key: 'transactions', path: '/transactions', label: '账单', icon: 'Notebook' },
  { key: 'statistics', path: '/statistics', label: '统计', icon: 'PieChart' },
  { key: 'profile', path: '/profile', label: '我的', icon: 'User' },
]

function isActive(item: any): boolean {
  const p = route.path
  if (item.path === '/') return p === '/'
  if (item.path === '/ledgers') return p === '/ledgers'
  return p === item.path || p.startsWith(item.path + '/')
}

function onSelectLedger(id: number) {
  ledgerStore.select(id)
  if (route.path.startsWith('/ledgers/')) {
    router.push('/ledgers')
  } else if (route.path === '/smart-entry' || route.path === '/assistant') {
    router.push(route.path)
  }
}

// ---- 通知 ----
const notifOpen = ref(false)
const notifLoading = ref(false)
const notifs = ref<any[]>([])
const unread = ref(0)

async function refreshUnread() {
  try {
    const data = await api.get('/notifications', { page_size: 1 })
    unread.value = data.unread_count || 0
  } catch {
    /* 忽略角标错误 */
  }
}

async function loadNotifs() {
  notifLoading.value = true
  try {
    const data = await api.get('/notifications', { page_size: 10 })
    notifs.value = data.items || []
    unread.value = data.unread_count || 0
  } catch (e) {
    showError(e)
  } finally {
    notifLoading.value = false
  }
}

async function markRead(n: any) {
  if (n.read) return
  try {
    await api.put(`/notifications/${n.id}/read`)
    n.read = true
    unread.value = Math.max(0, unread.value - 1)
  } catch (e) {
    showError(e)
  }
}

async function markAllRead() {
  try {
    await api.put('/notifications/read-all')
    notifs.value.forEach((n) => (n.read = true))
    unread.value = 0
  } catch (e) {
    showError(e)
  }
}

watch(
  () => route.fullPath,
  () => {
    refreshUnread()
  },
)

onMounted(() => {
  refreshUnread()
  setInterval(refreshUnread, 60000)
})

// ---- 用户菜单 ----
async function doLogout() {
  await auth.logout()
  ledgerStore.reset()
  router.replace('/login')
}

function onUserCmd(cmd: string) {
  if (cmd === 'profile') router.push('/profile')
  else if (cmd === 'admin') router.push('/admin')
  else if (cmd === 'logout') doLogout()
}
</script>

<style scoped>
.shell {
  display: flex;
  min-height: 100vh;
}

.sidebar {
  width: 232px;
  flex-shrink: 0;
  background: #fff;
  border-right: 1px solid var(--yl-line);
  padding: 18px 14px 16px;
  display: flex;
  flex-direction: column;
  position: sticky;
  top: 0;
  height: 100vh;
  overflow-y: auto;
}

.brand {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 2px 6px 14px;
}

.brand-logo {
  width: 38px;
  height: 38px;
  border-radius: 12px;
  background: linear-gradient(135deg, var(--yl-yellow), #f0a800);
  color: #3b2e05;
  font-weight: 900;
  font-size: 20px;
  display: flex;
  align-items: center;
  justify-content: center;
  box-shadow: 0 5px 12px rgba(240, 180, 20, 0.3);
}

.brand-text {
  display: flex;
  flex-direction: column;
  line-height: 1.2;
}

.brand-text strong {
  font-size: 18px;
  font-weight: 800;
}

.brand-text small {
  color: var(--yl-muted);
  font-size: 11px;
  letter-spacing: 0.4px;
}

.ledger-box {
  background: #fffaf0;
  border: 1px solid var(--yl-line);
  border-radius: 14px;
  padding: 10px 10px 12px;
  margin-bottom: 12px;
}

.ledger-label {
  font-size: 12px;
  color: var(--yl-muted);
  margin-bottom: 6px;
}

.ledger-select {
  width: 100%;
}

.opt-name {
  float: left;
}

.opt-role {
  float: right;
  color: var(--yl-muted);
  font-size: 12px;
}

.ledger-meta {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  flex-wrap: wrap;
}

.nav {
  display: flex;
  flex-direction: column;
  gap: 2px;
  flex: 1;
}

.nav-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 11px;
  color: #5e5543;
  font-size: 14px;
  transition: all 0.15s;
}

.nav-item:hover {
  background: #fff8e2;
  color: var(--yl-ink);
}

.nav-item.active {
  background: linear-gradient(90deg, #ffe9a3, #fff6d9);
  color: #5a4200;
  font-weight: 700;
}

.sidebar-foot {
  border-top: 1px solid var(--yl-line);
  margin-top: 12px;
  padding-top: 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.me {
  display: flex;
  align-items: center;
  gap: 9px;
}

.me-text {
  min-width: 0;
}

.me-name {
  font-weight: 600;
  font-size: 13px;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.avatar {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: var(--yl-yellow-soft);
  color: #7a5600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 13px;
  flex-shrink: 0;
}

.main {
  flex: 1;
  min-width: 0;
  display: flex;
  flex-direction: column;
}

.topbar {
  height: 56px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 24px;
  position: sticky;
  top: 0;
  z-index: 20;
  background: rgba(255, 251, 242, 0.92);
  backdrop-filter: blur(8px);
  border-bottom: 1px solid rgba(240, 230, 210, 0.7);
}

.topbar-left,
.topbar-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.crumb {
  font-size: 15px;
  font-weight: 700;
}

.icon-btn {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  border: 1px solid var(--yl-line);
  background: #fff;
  color: var(--yl-ink);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
}

.icon-btn:hover {
  background: #fff7dc;
}

.user-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  cursor: pointer;
  padding: 3px 6px 3px 3px;
  border-radius: 999px;
}

.user-chip:hover {
  background: #fff7dc;
}

.uname {
  font-size: 13px;
  font-weight: 600;
  max-width: 110px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.content {
  padding: 20px 24px 32px;
  flex: 1;
}

.notif-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-bottom: 8px;
  border-bottom: 1px solid var(--yl-line);
}

.notif-list {
  max-height: 340px;
  overflow-y: auto;
  min-height: 60px;
}

.notif-item {
  padding: 10px 6px;
  border-bottom: 1px dashed var(--yl-line);
  cursor: pointer;
  border-radius: 8px;
}

.notif-item:hover {
  background: #fffaf0;
}

.notif-item.unread {
  background: #fffdf4;
}

.notif-title {
  font-weight: 600;
  font-size: 13px;
  margin-bottom: 3px;
  display: flex;
  align-items: center;
  gap: 5px;
}

.unread-dot {
  background: var(--yl-red);
}

.notif-content {
  font-size: 12px;
  color: #6f6450;
  line-height: 1.5;
  margin-bottom: 3px;
}

.mobile-brand {
  font-weight: 800;
  font-size: 17px;
}

.mobile-ledger {
  width: 132px;
}

/* 移动端底部导航 */
.bottom-nav {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  height: 60px;
  background: #fff;
  border-top: 1px solid var(--yl-line);
  display: flex;
  z-index: 50;
  padding-bottom: env(safe-area-inset-bottom);
}

.bn-item {
  flex: 1;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  font-size: 11px;
  color: #8b806a;
}

.bn-item.active {
  color: #a67600;
  font-weight: 700;
}

@media (max-width: 768px) {
  .topbar {
    height: 52px;
    padding: 0 12px;
  }

  .content {
    padding: 12px 12px calc(76px + env(safe-area-inset-bottom));
  }
}
</style>
