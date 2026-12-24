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
          <span class="role-chip">{{ roleLabel(ledgerStore.myRole) }}</span>
          <span class="ledger-meta-text">{{ ledgerStore.current.base_currency }} · {{ ledgerStore.isShared ? '共享账本' : '个人账本' }}<template v-if="ledgerStore.current.member_count"> · {{ ledgerStore.current.member_count }} 名成员</template></span>
        </div>
        <button
          v-if="ledgerStore.currentId"
          class="invite-entry"
          type="button"
          @click="router.push(`/ledgers/${ledgerStore.currentId}/members`)"
        >
          <span class="invite-avatars" aria-hidden="true"><i>{{ initial }}</i><i>+</i></span>
          <span>{{ ledgerStore.perm.can_invite ? (ledgerStore.isShared ? '邀请亲近的人加入' : '邀请家人一起记账') : '查看成员与权限' }}</span>
          <el-icon><ArrowRight /></el-icon>
        </button>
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
          <span class="crumb hide-mobile">和亲近的人，记同一本账</span>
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
  { key: 'transactions', path: '/transactions', label: '账单', icon: 'Notebook' },
  { key: 'smart-entry', path: '/smart-entry', label: '记一笔', icon: 'MagicStick' },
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
.shell { display: flex; min-height: 100vh; }
.sidebar {
  width: 248px; flex-shrink: 0; position: sticky; top: 0; height: 100vh; overflow-y: auto;
  display: flex; flex-direction: column; padding: 20px 15px 16px;
  color: #f7ecd4; background: var(--yl-brown);
  border-right: 1px solid #1f160f;
  box-shadow: inset -1px 0 rgba(255,244,214,.06);
}
.brand { display: flex; align-items: center; gap: 11px; padding: 2px 7px 17px; }
.brand-logo { width: 40px; height: 40px; display: flex; align-items: center; justify-content: center; border-radius: 11px; background: var(--yl-yellow); color: var(--yl-brown); font-family: var(--yl-serif); font-size: 22px; font-weight: 900; }
.brand-text { display: flex; flex-direction: column; line-height: 1.18; }
.brand-text strong { color: #fff8e6; font-size: 19px; font-weight: 800; letter-spacing: .02em; }
.brand-text small { color: #cbb894; font-size: 11px; letter-spacing: .08em; text-transform: uppercase; }
.ledger-box { margin-bottom: 14px; padding: 12px; border: 1px solid rgba(247,236,212,.16); border-radius: 14px; background: rgba(255,248,230,.055); }
.ledger-label { margin-bottom: 7px; color: #cbb894; font-size: 12px; font-weight: 650; }
.ledger-select { width: 100%; }
.ledger-select :deep(.el-select__wrapper) { background: #fff8e6; box-shadow: 0 0 0 1px rgba(237,169,33,.35) inset; }
.ledger-select :deep(.el-select__selected-item) { color: var(--yl-brown); font-weight: 700; }
.opt-name { float: left; } .opt-role { float: right; color: var(--yl-muted); font-size: 12px; }
.ledger-meta { display: flex; align-items: center; gap: 7px; flex-wrap: wrap; margin-top: 9px; }
.role-chip { padding: 1px 8px; border-radius: 999px; background: rgba(237,169,33,.18); color: #ffd66e; font-size: 12px; font-weight: 700; }
.ledger-meta-text { color: #d9c8a8; font-size: 12px; }
.invite-entry { width: 100%; display: flex; align-items: center; gap: 8px; margin-top: 11px; padding: 9px 8px; border: 1px dashed rgba(255,214,110,.38); border-radius: 11px; background: transparent; color: #f7ecd4; cursor: pointer; text-align: left; font-size: 12px; font-weight: 650; }
.invite-entry:hover { background: rgba(237,169,33,.1); border-color: rgba(255,214,110,.65); }
.invite-entry > span:nth-child(2) { flex: 1; min-width: 0; }
.invite-avatars { display: inline-flex; flex-shrink: 0; }
.invite-avatars i { width: 22px; height: 22px; display: inline-flex; align-items: center; justify-content: center; border: 2px solid var(--yl-brown); border-radius: 50%; background: var(--yl-yellow); color: var(--yl-brown); font-size: 11px; font-style: normal; font-weight: 800; }
.invite-avatars i + i { margin-left: -7px; background: #f7ecd4; }
.nav { display: flex; flex: 1; flex-direction: column; gap: 3px; }
.nav-item { position: relative; display: flex; align-items: center; gap: 11px; padding: 10px 12px; border-radius: 10px; color: #d9c8a8; font-size: 14px; font-weight: 550; transition: background .15s, color .15s; }
.nav-item:hover { background: rgba(255,248,230,.07); color: #fff8e6; }
.nav-item.active { background: #fff3cf; color: var(--yl-brown); font-weight: 750; }
.nav-item.active::before { content: ''; position: absolute; left: -15px; top: 9px; bottom: 9px; width: 3px; border-radius: 0 3px 3px 0; background: var(--yl-yellow); }
.sidebar-foot { display: flex; flex-direction: column; gap: 8px; margin-top: 14px; padding-top: 13px; border-top: 1px solid rgba(247,236,212,.14); }
.me { display: flex; align-items: center; gap: 9px; padding: 0 4px; }
.me-text { min-width: 0; } .me-name { overflow: hidden; color: #fff8e6; font-size: 13px; font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.sidebar-foot .muted { color: #cbb894; }
.sidebar-foot :deep(.el-button) { justify-content: flex-start; color: #d9c8a8; }
.sidebar-foot :deep(.el-button:hover) { background: rgba(255,248,230,.07); color: #fff8e6; }
.avatar { width: 31px; height: 31px; display: inline-flex; flex-shrink: 0; align-items: center; justify-content: center; border-radius: 50%; background: var(--yl-yellow-soft); color: #7a5200; font-size: 13px; font-weight: 800; }
.main { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.topbar { height: 56px; position: sticky; top: 0; z-index: 20; display: flex; align-items: center; justify-content: space-between; padding: 0 26px; border-bottom: 1px solid rgba(216,198,164,.72); background: rgba(251,246,234,.94); backdrop-filter: blur(10px); }
.topbar-left, .topbar-right { display: flex; align-items: center; gap: 10px; }
.crumb { color: var(--yl-muted); font-family: var(--yl-serif); font-size: 14px; letter-spacing: .04em; }
.icon-btn { width: 37px; height: 37px; display: inline-flex; align-items: center; justify-content: center; border: 1px solid var(--yl-line-strong); border-radius: 50%; background: var(--yl-paper); color: var(--yl-ink); cursor: pointer; }
.icon-btn:hover { background: #fff3cf; }
.user-chip { display: inline-flex; align-items: center; padding: 2px; border-radius: 999px; cursor: pointer; }
.user-chip:hover { background: #fff3cf; }
.content { flex: 1; padding: 24px 28px 36px; }
.notif-head { display: flex; align-items: center; justify-content: space-between; padding-bottom: 8px; border-bottom: 1px solid var(--yl-line); }
.notif-list { max-height: 340px; min-height: 60px; overflow-y: auto; }
.notif-item { padding: 10px 6px; border-bottom: 1px dashed var(--yl-line); border-radius: 8px; cursor: pointer; }
.notif-item:hover { background: #fff8e8; } .notif-item.unread { background: #fffdf4; }
.notif-title { display: flex; align-items: center; gap: 5px; margin-bottom: 3px; font-size: 13px; font-weight: 650; }
.unread-dot { background: var(--yl-red); }
.notif-content { margin-bottom: 3px; color: var(--yl-ink-soft); font-size: 12px; line-height: 1.55; }
.mobile-brand { font-size: 17px; font-weight: 800; } .mobile-ledger { width: 132px; }
.bottom-nav { position: fixed; left: 0; right: 0; bottom: 0; z-index: 50; height: calc(62px + env(safe-area-inset-bottom)); display: flex; padding: 0 6px env(safe-area-inset-bottom); border-top: 1px solid var(--yl-line-strong); background: rgba(255,253,247,.97); }
.bn-item { flex: 1; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 2px; color: var(--yl-muted); font-size: 11px; }
.bn-item.active { color: #8f5d00; font-weight: 750; }
.bn-item:nth-child(3) .el-icon { width: 42px; height: 42px; margin-top: -20px; padding: 10px; border: 3px solid var(--yl-bg); border-radius: 50%; background: var(--yl-yellow); color: var(--yl-brown); box-shadow: 0 5px 14px rgba(160,105,0,.22); }
.bn-item:nth-child(3) { color: var(--yl-ink-soft); font-weight: 700; }
@media (max-width: 1100px) and (min-width: 769px) { .sidebar { width: 218px; } .content { padding-inline: 20px; } }
@media (max-width: 768px) { .topbar { height: 52px; padding: 0 12px; } .content { padding: 14px 12px calc(82px + env(safe-area-inset-bottom)); } }
</style>
