<template>
  <div class="page">
    <div class="page-head">
      <div class="flex">
        <el-button circle size="small" @click="router.push('/ledgers')"><el-icon><ArrowLeft /></el-icon></el-button>
        <div>
          <h2 class="page-title">成员管理</h2>
          <div class="page-sub">{{ detail ? `账本「${detail.name}」· 我的角色：${roleLabel(detail.my_role)}` : '加载中…' }}</div>
        </div>
      </div>
      <div class="flex" v-if="detail">
        <el-button type="primary" :disabled="detail.my_role === 'owner'" @click="leave">{{ detail.my_role === 'owner' ? '所有者不可退出' : '退出账本' }}</el-button>
      </div>
    </div>

    <div v-if="loadError" class="card">
      <el-empty :description="loadError"><el-button type="primary" @click="router.push('/ledgers')">返回账本管理</el-button></el-empty>
    </div>

    <template v-else-if="detail">
      <el-alert type="info" :closable="false" show-icon class="mb-12"
        title="角色说明：所有者拥有全部权限；管理员可协助管理成员、设置预算与分类，修改他人账单需所有者授权；普通成员可记账并修改自己的账单；只读成员仅可查看与导出。" />

      <!-- 成员列表 -->
      <div class="card" v-loading="loading">
        <div class="card-title">
          <span>成员（{{ members.length }}）</span>
          <div class="flex">
            <el-button v-if="detail.my_permissions.can_transfer_owner && detail.type === 'shared'" size="small" @click="openTransfer">转移所有权</el-button>
            <el-button v-if="detail.my_permissions.can_invite" size="small" type="primary" @click="openInvite"><el-icon><Plus /></el-icon>邀请成员</el-button>
          </div>
        </div>

        <div class="member-list">
          <div v-for="m in members" :key="m.id" class="member-row">
            <div class="flex" style="min-width: 0; flex: 1">
              <span class="avatar">{{ m.username.slice(0, 1).toUpperCase() }}</span>
              <div style="min-width: 0">
                <div class="m-name">
                  {{ m.username }}
                  <span v-if="m.user_id === me?.id" class="chip">我</span>
                </div>
                <div class="muted small">{{ m.email }} · 加入于 {{ fmtTime(m.joined_at) }}</div>
              </div>
            </div>

            <div class="member-ctrl">
              <el-tag v-if="!canManageRow(m)" size="small" :type="roleTagType(m.role)" effect="light">{{ roleLabel(m.role) }}</el-tag>
              <el-select v-else :model-value="m.role" size="small" style="width: 112px" @change="(v: string) => changeRole(m, v)">
                <el-option v-for="r in roleOptions" :key="r" :label="roleLabel(r)" :value="r" />
              </el-select>

              <template v-if="m.role === 'admin' && detail.my_role === 'owner'">
                <span class="perm-switch" :title="m.can_edit_others ? '已授权修改他人账单' : '未授权修改他人账单'">
                  <el-switch :model-value="m.can_edit_others" size="small" active-text="改他人账单" inline-prompt @change="(v: any) => updatePermission(m, 'can_edit_others', !!v)" />
                </span>
                <span class="perm-switch" :title="m.can_manage_members ? '已授权管理成员' : '未授权管理成员'">
                  <el-switch :model-value="m.can_manage_members" size="small" active-text="管理成员" inline-prompt @change="(v: any) => updatePermission(m, 'can_manage_members', !!v)" />
                </span>
              </template>
              <template v-else-if="m.role === 'admin'">
                <span class="chip">{{ m.can_edit_others ? '可改他人账单' : '不改他人账单' }}</span>
                <span class="chip">{{ m.can_manage_members ? '可管理成员' : '不管成员' }}</span>
              </template>

              <el-button v-if="canRemove(m)" text type="danger" size="small" @click="removeMember(m)">
                <el-icon><Delete /></el-icon>移除
              </el-button>
            </div>
          </div>
        </div>
        <div v-if="detail.type === 'personal'" class="muted small mt-12">个人账本默认只有你一名成员；可邀请他人加入协作，也可以新建共享账本。</div>
      </div>

      <!-- 待使用邀请码 -->
      <div class="card mt-16" v-if="detail.my_permissions.can_invite">
        <div class="card-title">
          <span>有效的账本邀请码</span>
          <span class="muted small">新成员在「账本管理 → 通过邀请码加入」输入即可加入</span>
        </div>
        <div v-if="!invitations.length" class="empty-tip">暂无有效的邀请码，点击「邀请成员」生成一个吧</div>
        <div v-else class="inv-list">
          <div v-for="inv in invitations" :key="inv.id" class="inv-row">
            <div>
              <span class="code-text">{{ inv.code }}</span>
              <el-tag size="small" :type="roleTagType(inv.role)" effect="light" class="ml-6">{{ roleLabel(inv.role) }}</el-tag>
            </div>
            <div class="muted small">
              已使用 {{ inv.used_count }}/{{ inv.max_uses }} 次 · 有效期至 {{ fmtDateTime(inv.expires_at) }}
            </div>
            <el-button size="small" @click="copy(inv.code)"><el-icon><CopyDocument /></el-icon>复制邀请码</el-button>
          </div>
        </div>
      </div>

      <!-- 权限速览 -->
      <div class="card mt-16">
        <div class="card-title">角色权限矩阵</div>
        <el-table :data="matrix" size="small">
          <el-table-column prop="item" label="操作" min-width="150" />
          <el-table-column prop="owner" label="所有者" width="90" align="center" />
          <el-table-column prop="admin" label="管理员" min-width="120" align="center" />
          <el-table-column prop="member" label="普通成员" width="90" align="center" />
          <el-table-column prop="viewer" label="只读成员" width="90" align="center" />
        </el-table>
      </div>
    </template>

    <!-- 邀请弹窗 -->
    <el-dialog v-model="inviteVisible" title="邀请成员" width="460px" destroy-on-close>
      <el-form label-position="top">
        <el-form-item label="邀请角色">
          <el-radio-group v-model="inviteForm.role">
            <el-radio-button v-for="r in inviteRoleOptions" :key="r" :value="r">{{ roleLabel(r) }}</el-radio-button>
          </el-radio-group>
          <div class="muted small mt-6">
            {{ inviteForm.role === 'admin' ? '管理员可协助管理成员、设置预算与分类；修改他人账单需你另行授权。' : inviteForm.role === 'member' ? '普通成员可以记账、使用智能记账与预算，并修改自己记录的账单。' : '只读成员只能查看与导出，不能新增或修改任何账单。' }}
          </div>
        </el-form-item>
        <div class="dlg-grid">
          <el-form-item label="最多可使用次数">
            <el-input-number v-model="inviteForm.max_uses" :min="1" :max="50" class="w-full" />
          </el-form-item>
          <el-form-item label="有效期（小时）">
            <el-input-number v-model="inviteForm.expires_in_hours" :min="1" :max="720" :step="24" class="w-full" />
          </el-form-item>
        </div>
      </el-form>
      <template #footer>
        <el-button @click="inviteVisible = false">取消</el-button>
        <el-button type="primary" :loading="inviting" @click="submitInvite">生成邀请码</el-button>
      </template>
    </el-dialog>

    <!-- 转移所有权弹窗 -->
    <el-dialog v-model="transferVisible" title="转移账本所有权" width="460px" destroy-on-close>
      <el-alert type="warning" :closable="false" show-icon class="mb-12" title="转移后你将成为管理员，接收人成为新的所有者，且此操作不可撤销。" />
      <el-form label-position="top">
        <el-form-item label="选择接收人（仅限管理员或普通成员）">
          <el-select v-model="transferUserId" placeholder="选择成员" class="w-full">
            <el-option v-for="m in transferCandidates" :key="m.user_id" :label="`${m.username}（${roleLabel(m.role)}）`" :value="m.user_id" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="transferVisible = false">取消</el-button>
        <el-button type="danger" :loading="transferring" :disabled="!transferUserId" @click="submitTransfer">确认转移</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ElMessageBox } from 'element-plus'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/http'
import { useAuthStore } from '../stores/auth'
import { useLedgerStore } from '../stores/ledger'
import { fmtDateTime, fmtTime, roleLabel, roleTagType } from '../utils/format'
import { copyText, showError, showSuccess, showWarn } from '../utils/ui'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const ledgerStore = useLedgerStore()
const me = computed(() => auth.user)

const ledgerId = computed(() => Number(route.params.id))
const detail = ref<any>(null)
const members = ref<any[]>([])
const invitations = ref<any[]>([])
const loading = ref(false)
const loadError = ref('')

const matrix = [
  { item: '查看账本与账单', owner: '✓', admin: '✓', member: '✓', viewer: '✓' },
  { item: '导出账单', owner: '✓', admin: '✓', member: '✓', viewer: '✓' },
  { item: '新增账单 / 智能记账', owner: '✓', admin: '✓', member: '✓', viewer: '—' },
  { item: '修改 / 删除自己的账单', owner: '✓', admin: '✓', member: '✓', viewer: '—' },
  { item: '修改他人账单', owner: '✓', admin: '按授权', member: '—', viewer: '—' },
  { item: '邀请成员', owner: '✓', admin: '✓', member: '—', viewer: '—' },
  { item: '管理成员', owner: '✓', admin: '按授权', member: '—', viewer: '—' },
  { item: '设置预算 / 管理分类', owner: '✓', admin: '✓', member: '—', viewer: '—' },
  { item: '编辑账本 / 转移所有权 / 删除账本', owner: '✓', admin: '—', member: '—', viewer: '—' },
]

const roleOptions = computed(() => (detail.value?.my_role === 'owner' ? ['admin', 'member', 'viewer'] : ['member', 'viewer']))
const inviteRoleOptions = computed(() => (detail.value?.my_role === 'owner' ? ['admin', 'member', 'viewer'] : ['member', 'viewer']))

function canManageRow(m: any): boolean {
  const d = detail.value
  if (!d || !d.my_permissions?.can_manage_members) return false
  if (m.role === 'owner') return false
  if (d.my_role === 'admin') {
    if (m.role === 'admin') return false
    if (m.user_id === me.value?.id) return false
  }
  if (m.user_id === me.value?.id) return false
  return true
}

function canRemove(m: any): boolean {
  const d = detail.value
  if (!d) return false
  if (m.role === 'owner') return false
  if (!d.my_permissions?.can_manage_members) return false
  if (m.user_id === me.value?.id) return false
  if (d.my_role === 'admin' && m.role === 'admin') return false
  return true
}

async function load() {
  loading.value = true
  loadError.value = ''
  try {
    const d = await api.get(`/ledgers/${ledgerId.value}`)
    detail.value = d
    const data = await api.get(`/ledgers/${ledgerId.value}/members`)
    members.value = data.members || []
    invitations.value = data.invitations || []
  } catch (e: any) {
    detail.value = null
    loadError.value = e?.message || '账本不存在或无权访问'
  } finally {
    loading.value = false
  }
}

async function copy(text: string) {
  const ok = await copyText(text)
  if (ok) showSuccess('已复制到剪贴板')
  else showWarn('复制失败，请手动选择复制')
}

// ---- 邀请 ----
const inviteVisible = ref(false)
const inviting = ref(false)
const inviteForm = reactive({ role: 'member', max_uses: 1, expires_in_hours: 72 })

function openInvite() {
  Object.assign(inviteForm, { role: 'member', max_uses: 1, expires_in_hours: 72 })
  inviteVisible.value = true
}

async function submitInvite() {
  inviting.value = true
  try {
    const inv = await api.post(`/ledgers/${ledgerId.value}/members/invite`, { ...inviteForm })
    inviteVisible.value = false
    await load()
    const copied = await copyText(inv.code)
    ElMessageBox.alert(
      `邀请码：${inv.code}\n角色：${roleLabel(inv.role)} · 可用 ${inv.max_uses} 次 · 有效期至 ${fmtDateTime(inv.expires_at)}${copied ? '\n已自动复制到剪贴板，发给对方即可。' : ''}`,
      '邀请码已生成',
      { confirmButtonText: '知道了', customStyle: { whiteSpace: 'pre-line' } },
    )
  } catch (e) {
    showError(e)
  } finally {
    inviting.value = false
  }
}

// ---- 成员操作 ----
async function changeRole(m: any, role: string) {
  try {
    await api.put(`/ledgers/${ledgerId.value}/members/${m.user_id}`, { role })
    showSuccess(`已将 ${m.username} 调整为${roleLabel(role)}`)
    await load()
  } catch (e) {
    showError(e)
  }
}

async function updatePermission(m: any, field: string, value: boolean) {
  try {
    await api.put(`/ledgers/${ledgerId.value}/members/${m.user_id}`, { [field]: value })
    showSuccess('权限已更新')
    await load()
  } catch (e) {
    showError(e)
  }
}

async function removeMember(m: any) {
  try {
    await ElMessageBox.confirm(`确认将 ${m.username} 移出账本吗？其历史账单仍会保留在账本中。`, '移除成员', {
      type: 'warning', confirmButtonText: '确认移除', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await api.delete(`/ledgers/${ledgerId.value}/members/${m.user_id}`)
    showSuccess('成员已移除')
    await load()
  } catch (e) {
    showError(e)
  }
}

async function leave() {
  try {
    await ElMessageBox.confirm('退出后将无法查看该账本的账单与统计，确认退出吗？', '退出账本', {
      type: 'warning', confirmButtonText: '确认退出', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await api.post(`/ledgers/${ledgerId.value}/members/leave`)
    showSuccess('已退出账本')
    await ledgerStore.loadLedgers()
    router.push('/ledgers')
  } catch (e) {
    showError(e)
  }
}

// ---- 转移所有权 ----
const transferVisible = ref(false)
const transferring = ref(false)
const transferUserId = ref<number | null>(null)
const transferCandidates = computed(() =>
  members.value.filter((m) => m.user_id !== me.value?.id && ['admin', 'member'].includes(m.role)),
)

function openTransfer() {
  transferUserId.value = null
  transferVisible.value = true
}

async function submitTransfer() {
  if (!transferUserId.value) return
  const target = members.value.find((m) => m.user_id === transferUserId.value)
  try {
    await ElMessageBox.confirm(`确认将账本「${detail.value.name}」的所有权转移给 ${target?.username} 吗？转移后你将成为管理员。`, '再次确认', {
      type: 'warning', confirmButtonText: '确认转移', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  transferring.value = true
  try {
    await api.post(`/ledgers/${ledgerId.value}/transfer-owner`, { user_id: transferUserId.value })
    showSuccess('所有权已转移')
    transferVisible.value = false
    await ledgerStore.loadLedgers()
    await load()
  } catch (e) {
    showError(e)
  } finally {
    transferring.value = false
  }
}

watch(
  () => route.params.id,
  () => {
    if (route.name === 'ledger-members') load()
  },
)

onMounted(load)
</script>

<style scoped>
.mb-12 {
  margin-bottom: 12px;
}

.mb-6 {
  margin-bottom: 6px;
}

.mt-6 {
  margin-top: 6px;
}

.ml-6 {
  margin-left: 6px;
}

.member-list {
  display: flex;
  flex-direction: column;
}

.member-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 2px;
  border-bottom: 1px dashed var(--yl-line);
  flex-wrap: wrap;
}

.member-row:last-child {
  border-bottom: none;
}

.avatar {
  width: 36px;
  height: 36px;
  border-radius: 50%;
  background: var(--yl-yellow-soft);
  color: #7a5600;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.m-name {
  font-weight: 600;
  display: flex;
  align-items: center;
  gap: 6px;
}

.member-ctrl {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.inv-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

.inv-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  border: 1px solid var(--yl-line);
  border-radius: 12px;
  padding: 10px 12px;
  background: #fffdf8;
}

.code-text {
  font-family: Consolas, Menlo, monospace;
  font-weight: 800;
  font-size: 15px;
  letter-spacing: 1px;
  color: #7a5600;
}

.dlg-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}

.w-full {
  width: 100%;
}

.perm-switch :deep(.el-switch__inner) {
  font-size: 10px;
}

@media (max-width: 768px) {
  .dlg-grid {
    grid-template-columns: 1fr;
  }

  .member-row {
    align-items: flex-start;
  }

  .member-ctrl {
    width: 100%;
    padding-left: 44px;
  }
}
</style>
