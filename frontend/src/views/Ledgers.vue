<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">账本管理</h2>
        <div class="page-sub">每个用户拥有个人账本，也可以创建共享账本或凭邀请码加入他人的共享账本。</div>
      </div>
      <el-button type="primary" @click="openCreate"><el-icon><Plus /></el-icon>新建账本</el-button>
    </div>

    <!-- 加入账本 -->
    <div class="card join-card">
      <div class="flex wrap" style="gap: 10px">
        <div class="grow" style="min-width: 220px">
          <div class="join-title">通过邀请码加入共享账本</div>
          <div class="muted small">向账本所有者/管理员索取邀请码（形如 YLXXXXXXXX），加入后按被授予的角色协作记账。</div>
        </div>
        <el-input v-model="joinCode" placeholder="输入账本邀请码" maxlength="32" style="width: 220px" @keyup.enter="joinLedger" />
        <el-button type="primary" plain :loading="joining" :disabled="!joinCode.trim()" @click="joinLedger">加入账本</el-button>
      </div>
    </div>

    <!-- 账本卡片 -->
    <div v-if="!ledgerStore.ledgers.length" class="card mt-16">
      <el-empty description="还没有账本，点击右上角新建一个吧" />
    </div>
    <div v-else class="ledger-grid mt-16">
      <div v-for="l in ledgerStore.ledgers" :key="l.id" class="card ledger-card" :class="{ current: l.id === ledgerStore.currentId }">
        <div class="flex between">
          <div class="flex" style="gap: 8px; min-width: 0">
            <span class="ledger-ico" :class="l.type === 'shared' ? 'shared' : 'personal'">
              <el-icon :size="18"><component :is="l.type === 'shared' ? 'UserFilled' : 'Wallet'" /></el-icon>
            </span>
            <div style="min-width: 0">
              <div class="l-name">{{ l.name }}</div>
              <div class="muted small">{{ l.type === 'shared' ? '共享账本' : '个人账本' }} · {{ l.member_count }} 名成员</div>
            </div>
          </div>
          <el-tag v-if="l.id === ledgerStore.currentId" size="small" type="warning" effect="dark">当前</el-tag>
        </div>

        <div class="muted small l-desc">{{ l.description || '暂无描述' }}</div>

        <div class="flex wrap l-meta">
          <span class="chip">本位币 {{ l.base_currency }}</span>
          <span class="chip">{{ l.timezone }}</span>
          <span class="chip">周起始：{{ l.week_start_day === 0 ? '周日' : '周一' }}</span>
          <el-tag size="small" :type="roleTagType(l.my_role)" effect="light">{{ roleLabel(l.my_role) }}</el-tag>
        </div>

        <div class="flex wrap l-actions">
          <el-button v-if="l.id !== ledgerStore.currentId" size="small" type="primary" @click="enterLedger(l)">进入账本</el-button>
          <el-button v-else size="small" @click="router.push('/')">回到首页</el-button>
          <el-button size="small" @click="router.push(`/ledgers/${l.id}/members`)">成员</el-button>
          <el-button size="small" @click="router.push(`/ledgers/${l.id}/categories`)">分类</el-button>
          <el-button v-if="l.my_role === 'owner'" size="small" @click="openEdit(l)">编辑</el-button>
          <el-button v-if="l.my_role === 'owner'" size="small" type="danger" text @click="removeLedger(l)">删除</el-button>
          <el-button v-else size="small" type="danger" text @click="leaveLedger(l)">退出</el-button>
        </div>
      </div>
    </div>

    <!-- 新建 / 编辑弹窗 -->
    <el-dialog v-model="dialogVisible" :title="editingId ? '编辑账本' : '新建账本'" width="540px" destroy-on-close>
      <el-form label-position="top">
        <el-form-item label="账本名称">
          <el-input v-model="form.name" maxlength="40" show-word-limit placeholder="例如：家庭账本、旅行账本" />
        </el-form-item>
        <el-form-item label="账本类型">
          <el-radio-group v-model="form.type" :disabled="!!editingId">
            <el-radio-button value="shared">共享账本</el-radio-button>
            <el-radio-button value="personal">个人账本</el-radio-button>
          </el-radio-group>
          <div class="muted small mt-6">类型创建后不可修改；共享账本可邀请成员协作。</div>
        </el-form-item>
        <div class="dlg-grid">
          <el-form-item label="本位币（默认记账/统计币种）">
            <el-select v-model="form.base_currency" class="w-full">
              <el-option v-for="c in currencies" :key="c" :label="c" :value="c" />
            </el-select>
          </el-form-item>
          <el-form-item label="周起始日（用于周统计/周预算）">
            <el-radio-group v-model="form.week_start_day">
              <el-radio-button :value="1">周一</el-radio-button>
              <el-radio-button :value="0">周日</el-radio-button>
            </el-radio-group>
          </el-form-item>
        </div>
        <el-form-item label="时区（账本自然日归属）">
          <el-select v-model="form.timezone" filterable allow-create class="w-full">
            <el-option v-for="t in timezones" :key="t" :label="t" :value="t" />
          </el-select>
        </el-form-item>
        <el-form-item label="描述">
          <el-input v-model="form.description" maxlength="255" placeholder="可选，例如：一家三口的日常开销" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="dialogVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitLedger">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ElMessageBox } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/http'
import { useLedgerStore } from '../stores/ledger'
import { CURRENCY_CODES, roleLabel, roleTagType } from '../utils/format'
import { showError, showSuccess, showWarn } from '../utils/ui'

const router = useRouter()
const ledgerStore = useLedgerStore()
const currencies = CURRENCY_CODES
const timezones = [
  'Asia/Shanghai', 'Asia/Hong_Kong', 'Asia/Tokyo', 'Asia/Singapore', 'Asia/Bangkok',
  'Europe/London', 'Europe/Paris', 'America/New_York', 'America/Los_Angeles',
  'Australia/Sydney', 'UTC',
]

const joinCode = ref('')
const joining = ref(false)

async function joinLedger() {
  const code = joinCode.value.trim()
  if (!code) return
  joining.value = true
  try {
    const data = await api.post('/invitations/accept', { code })
    showSuccess(`已加入账本「${data.name}」`)
    joinCode.value = ''
    await ledgerStore.loadLedgers()
    ledgerStore.select(data.id)
    router.push('/')
  } catch (e) {
    showError(e)
  } finally {
    joining.value = false
  }
}

const dialogVisible = ref(false)
const saving = ref(false)
const editingId = ref<number | null>(null)
const form = reactive<any>({
  name: '',
  type: 'shared',
  base_currency: 'CNY',
  timezone: 'Asia/Shanghai',
  week_start_day: 1,
  description: '',
})

function openCreate() {
  editingId.value = null
  Object.assign(form, {
    name: '',
    type: 'shared',
    base_currency: 'CNY',
    timezone: 'Asia/Shanghai',
    week_start_day: 1,
    description: '',
  })
  dialogVisible.value = true
}

function openEdit(l: any) {
  editingId.value = l.id
  Object.assign(form, {
    name: l.name,
    type: l.type,
    base_currency: l.base_currency,
    timezone: l.timezone,
    week_start_day: l.week_start_day,
    description: l.description || '',
  })
  dialogVisible.value = true
}

async function submitLedger() {
  if (!form.name.trim()) {
    showWarn('请输入账本名称')
    return
  }
  saving.value = true
  try {
    const payload: any = {
      name: form.name.trim(),
      base_currency: form.base_currency,
      timezone: form.timezone,
      week_start_day: Number(form.week_start_day),
      description: form.description || null,
    }
    if (editingId.value) {
      await api.put(`/ledgers/${editingId.value}`, payload)
      showSuccess('账本已更新')
      await ledgerStore.loadLedgers()
    } else {
      const created = await api.post('/ledgers', { ...payload, type: form.type })
      showSuccess('账本已创建')
      await ledgerStore.loadLedgers()
      ledgerStore.select(created.id)
    }
    dialogVisible.value = false
  } catch (e) {
    showError(e)
  } finally {
    saving.value = false
  }
}

function enterLedger(l: any) {
  ledgerStore.select(l.id)
  router.push('/')
}

async function removeLedger(l: any) {
  try {
    await ElMessageBox.confirm(
      `确认删除共享账本「${l.name}」吗？删除后所有成员都将无法访问其中的账单、预算与报告（软删除，历史数据保留在数据库中）。`,
      '删除账本',
      { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' },
    )
  } catch {
    return
  }
  try {
    await api.delete(`/ledgers/${l.id}`)
    showSuccess('账本已删除')
    await ledgerStore.loadLedgers()
  } catch (e) {
    showError(e)
  }
}

async function leaveLedger(l: any) {
  try {
    await ElMessageBox.confirm(`确认退出账本「${l.name}」吗？退出后将无法再查看其中的账单。`, '退出账本', {
      type: 'warning',
      confirmButtonText: '确认退出',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await api.post(`/ledgers/${l.id}/members/leave`)
    showSuccess('已退出账本')
    await ledgerStore.loadLedgers()
  } catch (e) {
    showError(e)
  }
}

onMounted(() => {
  ledgerStore.loadLedgers()
})
</script>

<style scoped>
.join-card {
  background: linear-gradient(135deg, #fffdf6, #fff6da);
}

.join-title {
  font-weight: 700;
  margin-bottom: 2px;
}

.ledger-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
  gap: 14px;
}

.ledger-card {
  display: flex;
  flex-direction: column;
  gap: 10px;
  transition: all 0.15s;
}

.ledger-card.current {
  border-color: #edc552;
  box-shadow: 0 8px 22px rgba(230, 180, 40, 0.16);
}

.ledger-ico {
  width: 36px;
  height: 36px;
  border-radius: 11px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.ledger-ico.shared {
  background: #e8f3ff;
  color: #2f7fe0;
}

.ledger-ico.personal {
  background: #fff2c4;
  color: #a67600;
}

.l-name {
  font-weight: 800;
  font-size: 16px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.l-desc {
  min-height: 18px;
  line-height: 1.5;
}

.l-meta {
  gap: 6px;
}

.l-actions {
  gap: 6px;
  margin-top: auto;
  padding-top: 4px;
}

.dlg-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}

.w-full {
  width: 100%;
}

.mt-6 {
  margin-top: 6px;
}

@media (max-width: 768px) {
  .ledger-grid {
    grid-template-columns: 1fr;
  }

  .dlg-grid {
    grid-template-columns: 1fr;
  }
}
</style>
