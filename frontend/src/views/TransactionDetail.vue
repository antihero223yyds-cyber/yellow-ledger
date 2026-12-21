<template>
  <div class="page">
    <div class="page-head">
      <div class="flex">
        <el-button circle size="small" @click="router.back()"><el-icon><ArrowLeft /></el-icon></el-button>
        <div>
          <h2 class="page-title">账单详情</h2>
          <div class="page-sub">每笔账单的变更都会保留审计记录</div>
        </div>
      </div>
      <div class="flex" v-if="tx">
        <el-button v-if="!tx.deleted_at && canEdit" @click="openEdit"><el-icon><Edit /></el-icon>编辑</el-button>
        <el-button v-if="!tx.deleted_at && canEdit" type="danger" plain @click="removeTx"><el-icon><Delete /></el-icon>删除</el-button>
        <el-button v-if="tx.deleted_at && canEdit" type="primary" @click="restoreTx"><el-icon><RefreshLeft /></el-icon>恢复账单</el-button>
      </div>
    </div>

    <div v-if="loading" class="card"><el-skeleton :rows="5" animated /></div>
    <div v-else-if="errorMsg" class="card">
      <el-empty :description="errorMsg">
        <el-button type="primary" @click="router.push('/transactions')">返回账单列表</el-button>
      </el-empty>
    </div>

    <template v-else-if="tx">
      <el-alert v-if="tx.deleted_at" type="info" :closable="false" show-icon class="mb-12" title="该账单已被软删除，不计入统计与预算；可在右上角恢复。" />

      <div class="card detail-hero">
        <div class="flex between wrap">
          <div>
            <div class="muted small">
              {{ tx.transaction_date }} · {{ tx.category_name }} · {{ typeLabel(tx.type) }}
            </div>
            <div class="hero-amount money" :class="'text-' + tx.type">
              {{ tx.type === 'expense' ? '-' : '+' }}{{ fmtMoney(tx.amount, tx.currency) }}
              <span class="hero-currency">{{ tx.currency }}</span>
            </div>
            <div class="hero-note">{{ tx.note || '（无备注）' }}</div>
          </div>
          <span class="cat-badge" :style="{ background: tx.category_color }">
            <el-icon :size="26" color="#fff"><component :is="resolveIcon(tx.category_icon)" /></el-icon>
          </span>
        </div>
      </div>

      <div class="detail-grid mt-16">
        <div class="card">
          <div class="card-title">基础信息</div>
          <el-descriptions :column="1" border>
            <el-descriptions-item label="账单编号">#{{ tx.id }}</el-descriptions-item>
            <el-descriptions-item label="收支类型">{{ typeLabel(tx.type) }}</el-descriptions-item>
            <el-descriptions-item label="金额 / 币种">{{ fmtMoney(tx.amount, tx.currency) }} {{ tx.currency }}</el-descriptions-item>
            <el-descriptions-item label="分类">{{ tx.category_name }}</el-descriptions-item>
            <el-descriptions-item label="记录人">{{ tx.creator_name }}</el-descriptions-item>
            <el-descriptions-item label="交易日期">{{ tx.transaction_date }}（账本时区）</el-descriptions-item>
            <el-descriptions-item v-if="tx.refund_of_id" label="关联原支出">
              <span class="link" @click="router.push(`/transactions/${tx.refund_of_id}`)">查看原支出 #{{ tx.refund_of_id }}</span>
            </el-descriptions-item>
            <el-descriptions-item label="状态">{{ tx.deleted_at ? '已删除' : '正常' }}</el-descriptions-item>
            <el-descriptions-item label="创建 / 更新">{{ fmtDateTime(tx.created_at) }} / {{ fmtDateTime(tx.updated_at) }}</el-descriptions-item>
          </el-descriptions>
          <div v-if="tx.refund_of_id && original" class="original-box mt-12">
            <div class="muted small">原支出账单</div>
            <div class="flex between mt-6">
              <span>{{ original.transaction_date }} · {{ original.note || original.category_name }} · {{ original.category_name }}</span>
              <span class="money">{{ fmtMoney(original.amount, original.currency) }}</span>
            </div>
          </div>
        </div>

        <div class="card">
          <div class="card-title">
            <span>变更记录（审计）</span>
            <span class="muted small">{{ audits.length }} 条</span>
          </div>
          <div v-if="!audits.length" class="empty-tip">暂无审计记录</div>
          <div v-else class="audit-list">
            <div v-for="a in audits" :key="a.id" class="audit-item">
              <div class="flex between">
                <div class="flex" style="gap: 6px">
                  <el-tag size="small" :type="auditTagType(a.action)">{{ auditActionLabel(a.action) }}</el-tag>
                  <span class="audit-op">{{ a.operator_name || `用户#${a.operator_id}` }}</span>
                </div>
                <span class="muted small">{{ fmtDateTime(a.created_at) }}</span>
              </div>
              <div v-if="a.changes" class="audit-changes">
                <div v-for="(v, k) in a.changes" :key="k" class="change-line">
                  <span class="muted">{{ fieldLabel(k) }}：</span>
                  <span class="old-val">{{ displayValue(k, v.from) }}</span>
                  <span class="arrow">→</span>
                  <span class="new-val">{{ displayValue(k, v.to) }}</span>
                </div>
              </div>
              <div v-else class="muted small mt-6">快照：{{ snapshotText(a.snapshot) }}</div>
            </div>
          </div>
        </div>
      </div>
    </template>

    <!-- 编辑弹窗 -->
    <el-dialog v-model="editVisible" title="编辑账单" width="520px" destroy-on-close>
      <el-form label-position="top">
        <div class="edit-grid">
          <el-form-item label="金额">
            <el-input-number v-model="editForm.amount" :min="0" :precision="2" :step="1" controls-position="right" class="w-full" />
          </el-form-item>
          <el-form-item label="币种">
            <el-select v-model="editForm.currency" class="w-full" :disabled="tx?.type === 'refund' || hasRefunds">
              <el-option v-for="c in currencies" :key="c" :label="c" :value="c" />
            </el-select>
          </el-form-item>
          <el-form-item label="分类">
            <el-select v-model="editForm.category_id" clearable placeholder="未分类" class="w-full">
              <el-option v-for="c in editCats" :key="c.id" :label="c.name" :value="c.id" />
            </el-select>
          </el-form-item>
          <el-form-item label="日期">
            <el-date-picker v-model="editForm.transaction_at" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" :clearable="false" class="w-full" />
          </el-form-item>
        </div>
        <el-form-item label="备注">
          <el-input v-model="editForm.note" maxlength="255" show-word-limit />
        </el-form-item>
        <div v-if="tx?.type === 'expense'" class="muted small">提示：若该支出已有关联退款，则不能修改币种，且金额不能小于已退款总额。</div>
      </el-form>
      <template #footer>
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitEdit">保存修改</el-button>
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
import { CURRENCY_CODES, auditActionLabel, fmtDateTime, fmtMoney, typeLabel } from '../utils/format'
import { resolveIcon } from '../utils/icons'
import { showError, showSuccess, showWarn } from '../utils/ui'

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const ledgerStore = useLedgerStore()

const loading = ref(true)
const errorMsg = ref('')
const tx = ref<any>(null)
const audits = ref<any[]>([])
const original = ref<any>(null)
const hasRefunds = ref(false)
const saving = ref(false)
const editVisible = ref(false)
const currencies = CURRENCY_CODES
const allCats = ref<any[]>([])

const editForm = reactive<any>({ amount: 0, currency: 'CNY', category_id: null, transaction_at: '', note: '', _origDate: '', _iso: '' })

const canEdit = computed(() => {
  if (!tx.value) return false
  const role = ledgerStore.myRole
  const mine = tx.value.created_by === authStore.user?.id
  if (mine) return ['owner', 'admin', 'member'].includes(role)
  if (role === 'owner') return true
  if (role === 'admin' && ledgerStore.perm.can_edit_others) return true
  return false
})

const editCats = computed(() => {
  const want = tx.value?.type === 'income' ? 'income' : 'expense'
  return allCats.value.filter((c) => c.type === want && (c.is_active || c.id === tx.value?.category_id))
})

function auditTagType(action: string): string {
  return ({ create: 'success', update: 'warning', delete: 'danger', restore: 'info' } as any)[action] || 'info'
}

function fieldLabel(key: any): string {
  return ({ type: '类型', amount: '金额', currency: '币种', category_id: '分类', transaction_at: '交易时间', note: '备注', refund_of_id: '关联原支出' } as any)[key] || key
}

function displayValue(key: any, v: any): string {
  if (v === null || v === undefined) return '空'
  if (key === 'type') return typeLabel(v)
  if (key === 'transaction_at') return fmtDateTime(v)
  if (key === 'category_id') {
    const c = allCats.value.find((x) => x.id === v)
    return c ? c.name : `#${v}`
  }
  if (key === 'refund_of_id') return `#${v}`
  return String(v)
}

function snapshotText(s: any): string {
  if (!s) return '-'
  return `${typeLabel(s.type)} ${s.amount} ${s.currency} · ${s.note || '无备注'}${s.deleted_at ? ' · 已删除' : ''}`
}

async function load() {
  loading.value = true
  errorMsg.value = ''
  try {
    const id = Number(route.params.id)
    const data = await api.get(`/transactions/${id}`)
    tx.value = data
    audits.value = await api.get(`/transactions/${id}/audits`)
    if (data.refund_of_id) {
      try {
        original.value = await api.get(`/transactions/${data.refund_of_id}`)
      } catch {
        original.value = null
      }
    } else {
      original.value = null
    }
    if (data.ledger_id === ledgerStore.currentId) {
      const cats = await api.get(`/ledgers/${data.ledger_id}/categories`, { include_inactive: true })
      allCats.value = cats
    }
  } catch (e: any) {
    errorMsg.value = e?.message || '账单不存在或无权查看'
  } finally {
    loading.value = false
  }
}

function openEdit() {
  if (!tx.value) return
  Object.assign(editForm, {
    amount: Number(tx.value.amount),
    currency: tx.value.currency,
    category_id: tx.value.category_id || null,
    transaction_at: tx.value.transaction_date,
    note: tx.value.note || '',
    _origDate: tx.value.transaction_date,
    _iso: tx.value.transaction_at,
  })
  editVisible.value = true
}

async function submitEdit() {
  if (!tx.value) return
  if (editForm.amount === null || Number(editForm.amount) <= 0) {
    showWarn('请输入大于 0 的金额')
    return
  }
  const when = editForm.transaction_at === editForm._origDate && editForm._iso ? editForm._iso : editForm.transaction_at
  saving.value = true
  try {
    await api.put(`/transactions/${tx.value.id}`, {
      amount: String(editForm.amount),
      currency: editForm.currency,
      category_id: editForm.category_id || null,
      transaction_at: when,
      note: editForm.note || '',
    })
    showSuccess('账单已更新')
    editVisible.value = false
    await load()
  } catch (e: any) {
    if (e?.details?.remaining_refundable !== undefined) {
      showError({ message: `${e.message}（剩余可退：${e.details.remaining_refundable} ${e.details.currency}）` })
    } else {
      showError(e)
    }
  } finally {
    saving.value = false
  }
}

async function removeTx() {
  if (!tx.value) return
  try {
    await ElMessageBox.confirm('确认删除该账单吗？删除后计入“已删除”，不会参与统计与预算。', '删除账单', { type: 'warning', confirmButtonText: '确认删除', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await api.delete(`/transactions/${tx.value.id}`)
    showSuccess('账单已删除')
    await load()
  } catch (e) {
    showError(e)
  }
}

async function restoreTx() {
  if (!tx.value) return
  try {
    await api.post(`/transactions/${tx.value.id}/restore`)
    showSuccess('账单已恢复')
    await load()
  } catch (e) {
    showError(e)
  }
}

watch(() => route.params.id, () => {
  if (route.name === 'transaction-detail') load()
})

onMounted(load)
</script>

<style scoped>
.detail-hero {
  background: linear-gradient(135deg, #fffdf7, #fff6dd);
}

.hero-amount {
  font-size: 34px;
  margin: 6px 0 4px;
  line-height: 1.2;
  word-break: break-all;
}

.hero-currency {
  font-size: 14px;
  color: var(--yl-muted);
  font-weight: 600;
  margin-left: 4px;
}

.hero-note {
  font-size: 14px;
  color: #5e5543;
  word-break: break-all;
}

.cat-badge {
  width: 54px;
  height: 54px;
  border-radius: 16px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.detail-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
}

.original-box {
  background: #fff8e6;
  border: 1px solid #f3e0b0;
  border-radius: 12px;
  padding: 10px 12px;
  font-size: 13px;
}

.audit-list {
  display: flex;
  flex-direction: column;
  gap: 10px;
  max-height: 520px;
  overflow-y: auto;
}

.audit-item {
  border: 1px solid var(--yl-line);
  border-radius: 12px;
  padding: 10px 12px;
  background: #fffdf8;
}

.audit-op {
  font-size: 13px;
  font-weight: 600;
}

.audit-changes {
  margin-top: 8px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.change-line {
  font-size: 12px;
  line-height: 1.6;
  word-break: break-all;
}

.old-val {
  color: #a09888;
  text-decoration: line-through;
}

.arrow {
  margin: 0 4px;
  color: var(--yl-muted);
}

.new-val {
  color: var(--yl-ink);
  font-weight: 600;
}

.mt-6 {
  margin-top: 6px;
}

.edit-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}

.w-full {
  width: 100%;
}

@media (max-width: 768px) {
  .detail-grid {
    grid-template-columns: 1fr;
  }

  .hero-amount {
    font-size: 28px;
  }

  .edit-grid {
    grid-template-columns: 1fr;
  }
}
</style>
