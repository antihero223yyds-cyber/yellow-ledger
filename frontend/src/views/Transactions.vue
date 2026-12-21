<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">账单管理</h2>
        <div class="page-sub">支持筛选、搜索、日历视图、批量导出 CSV；删除为软删除并保留审计与恢复能力。</div>
      </div>
      <div class="flex">
        <el-button :loading="exporting" @click="exportCsv">
          <el-icon><Download /></el-icon><span>导出 CSV</span>
        </el-button>
        <el-button v-if="ledgerStore.perm.can_add_transaction" type="primary" @click="openCreate">
          <el-icon><Plus /></el-icon><span>记一笔</span>
        </el-button>
      </div>
    </div>

    <div v-if="!ledgerStore.current" class="card">
      <el-empty description="请先创建或加入账本"><el-button type="primary" @click="router.push('/ledgers')">账本管理</el-button></el-empty>
    </div>

    <template v-else>
      <!-- 筛选区 -->
      <div class="card filter-card">
        <div class="filter-grid">
          <el-select v-model="filters.type" placeholder="全部类型" clearable>
            <el-option label="支出" value="expense" />
            <el-option label="收入" value="income" />
            <el-option label="退款" value="refund" />
          </el-select>
          <el-select v-model="filters.category_id" placeholder="全部分类" clearable filterable>
            <el-option-group label="支出分类">
              <el-option v-for="c in expenseCats" :key="'e' + c.id" :label="c.name" :value="c.id" />
            </el-option-group>
            <el-option-group label="收入分类">
              <el-option v-for="c in incomeCats" :key="'i' + c.id" :label="c.name" :value="c.id" />
            </el-option-group>
          </el-select>
          <el-select v-model="filters.currency" placeholder="全部币种" clearable>
            <el-option v-for="c in currencies" :key="c" :label="c" :value="c" />
          </el-select>
          <el-select v-if="members.length > 1" v-model="filters.created_by" placeholder="记录人" clearable>
            <el-option v-for="m in members" :key="m.user_id" :label="m.username" :value="m.user_id" />
          </el-select>
          <el-date-picker
            v-model="dateRange"
            type="daterange"
            value-format="YYYY-MM-DD"
            start-placeholder="开始日期"
            end-placeholder="结束日期"
            range-separator="至"
            class="date-range"
          />
          <el-input v-model="filters.keyword" placeholder="搜索备注关键词" clearable maxlength="100" @keyup.enter="search" />
          <div class="flex filter-actions">
            <el-button type="primary" @click="search"><el-icon><Search /></el-icon>查询</el-button>
            <el-button @click="resetFilters"><el-icon><Refresh /></el-icon>重置</el-button>
          </div>
        </div>
        <div v-if="isManager" class="flex mt-12">
          <el-switch v-model="filters.include_deleted" size="small" @change="search" />
          <span class="muted small">包含已删除账单（仅所有者/管理员可见，可在详情中恢复）</span>
        </div>
      </div>

      <!-- 视图切换 -->
      <div class="flex between wrap mt-16 mb-12">
        <el-radio-group v-model="viewMode" size="small" @change="onViewChange">
          <el-radio-button value="list">列表视图</el-radio-button>
          <el-radio-button value="calendar">日历视图</el-radio-button>
        </el-radio-group>
        <div class="muted small" v-if="viewMode === 'list'">共 {{ total }} 笔账单</div>
        <div class="flex" v-if="viewMode === 'calendar'">
          <el-date-picker v-model="calMonthStr" type="month" value-format="YYYY-MM" format="YYYY年MM月" :clearable="false" size="small" style="width: 140px" />
        </div>
      </div>

      <!-- 列表视图 -->
      <div v-if="viewMode === 'list'" class="card" v-loading="loading">
        <div v-if="!items.length" class="empty-tip">
          没有符合条件的账单
          <div v-if="ledgerStore.perm.can_add_transaction" class="mt-8">
            <el-button size="small" type="primary" plain @click="openCreate">记一笔</el-button>
          </div>
        </div>

        <!-- 桌面表格 -->
        <el-table v-if="items.length" class="hide-mobile" :data="items" @row-click="goDetail">
          <el-table-column label="日期" width="110">
            <template #default="{ row }">{{ row.transaction_date }}</template>
          </el-table-column>
          <el-table-column label="类型" width="76">
            <template #default="{ row }">
              <el-tag size="small" :type="row.type === 'income' ? 'success' : row.type === 'refund' ? 'warning' : 'danger'" effect="light">
                {{ typeLabel(row.type) }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="分类" width="120">
            <template #default="{ row }">
              <span class="flex" style="gap: 6px">
                <span class="dot" :style="{ background: row.category_color }"></span>{{ row.category_name }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="备注" min-width="180">
            <template #default="{ row }">
              <span :class="{ 'deleted-text': row.deleted_at }">{{ row.note || '—' }}</span>
              <el-tag v-if="row.deleted_at" size="small" type="info" class="ml-6">已删除</el-tag>
              <el-tag v-if="row.refund_of_id" size="small" type="warning" effect="plain" class="ml-6">已关联原支出 #{{ row.refund_of_id }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="记录人" width="100" v-if="isShared">
            <template #default="{ row }">{{ row.creator_name }}</template>
          </el-table-column>
          <el-table-column label="金额" width="130" align="right">
            <template #default="{ row }">
              <span class="money" :class="'text-' + row.type">
                {{ row.type === 'expense' ? '-' : '+' }}{{ fmtMoney(row.amount, row.currency) }}
              </span>
            </template>
          </el-table-column>
          <el-table-column label="操作" width="150" align="right">
            <template #default="{ row }">
              <div class="op-btns">
                <template v-if="!row.deleted_at">
                  <el-button text type="primary" size="small" @click.stop="goDetail(row)">详情</el-button>
                  <el-button v-if="canEdit(row)" text type="primary" size="small" @click.stop="openEdit(row)">编辑</el-button>
                  <el-button v-if="canEdit(row)" text type="danger" size="small" @click.stop="removeTx(row)">删除</el-button>
                </template>
                <template v-else>
                  <el-button v-if="canEdit(row)" text type="primary" size="small" @click.stop="restoreTx(row)">恢复</el-button>
                </template>
              </div>
            </template>
          </el-table-column>
        </el-table>

        <!-- 移动端卡片 -->
        <div v-if="items.length" class="show-mobile tx-cards">
          <div v-for="row in items" :key="row.id" class="tx-card" :class="{ 'is-deleted': row.deleted_at }" @click="goDetail(row)">
            <div class="flex between">
              <span class="flex" style="gap: 6px">
                <span class="dot" :style="{ background: row.category_color }"></span>
                <strong>{{ row.category_name }}</strong>
                <el-tag size="small" :type="row.type === 'income' ? 'success' : row.type === 'refund' ? 'warning' : 'danger'" effect="light">{{ typeLabel(row.type) }}</el-tag>
              </span>
              <span class="money" :class="'text-' + row.type">{{ row.type === 'expense' ? '-' : '+' }}{{ fmtMoney(row.amount, row.currency) }}</span>
            </div>
            <div class="mt-6 tx-note">{{ row.note || '（无备注）' }}</div>
            <div class="flex between mt-6">
              <span class="muted small">{{ row.transaction_date }} · {{ row.creator_name }}</span>
              <span class="flex" style="gap: 2px">
                <template v-if="!row.deleted_at">
                  <el-button v-if="canEdit(row)" text type="primary" size="small" @click.stop="openEdit(row)">编辑</el-button>
                  <el-button v-if="canEdit(row)" text type="danger" size="small" @click.stop="removeTx(row)">删除</el-button>
                </template>
                <el-button v-else-if="canEdit(row)" text type="primary" size="small" @click.stop="restoreTx(row)">恢复</el-button>
                <el-tag v-if="row.deleted_at" size="small" type="info">已删除</el-tag>
              </span>
            </div>
          </div>
        </div>

        <div v-if="items.length" class="pager">
          <el-pagination
            v-model:current-page="pageNo"
            v-model:page-size="pageSize"
            :total="total"
            :page-sizes="[10, 20, 50, 100]"
            layout="total, sizes, prev, pager, next"
            background
            small
            @current-change="loadList"
            @size-change="search"
          />
        </div>
      </div>

      <!-- 日历视图 -->
      <div v-else class="card" v-loading="calLoading">
        <div class="calendar">
          <div class="cal-head">
            <div v-for="w in weekHeaders" :key="w" class="cal-wd">{{ w }}</div>
          </div>
          <div class="cal-grid">
            <div v-for="(cell, idx) in calendarCells" :key="idx" class="cal-cell" :class="{ blank: !cell.day, today: cell.isToday }" @click="cell.day && pickDay(cell)">
              <template v-if="cell.day">
                <div class="cal-day">{{ cell.day }}</div>
                <div v-if="cell.data" class="cal-entries">
                  <div v-for="e in cell.entries.slice(0, 2)" :key="e.currency" class="cal-entry" :class="e.net >= 0 ? 'text-income' : 'text-expense'">
                    {{ e.currency }} {{ e.net >= 0 ? '+' : '-' }}{{ Math.abs(e.net).toFixed(2) }}
                  </div>
                  <div v-if="cell.data.count" class="cal-count">{{ cell.data.count }} 笔</div>
                </div>
              </template>
            </div>
          </div>
        </div>
        <div class="muted small mt-12">日历按账本时区显示每日收支净额（收入为正，净支出为负），点击某一天可查看当天账单明细。</div>
      </div>

      <!-- 记一笔/编辑弹窗 -->
      <el-dialog v-model="dialogVisible" :title="isEdit ? '编辑账单' : '记一笔'" width="560px" destroy-on-close>
        <el-form label-position="top">
          <el-form-item label="类型">
            <el-radio-group v-model="form.type">
              <el-radio-button value="expense">支出</el-radio-button>
              <el-radio-button value="income">收入</el-radio-button>
              <el-radio-button value="refund">退款</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <div class="dialog-grid">
            <el-form-item label="金额">
              <el-input-number v-model="form.amount" :min="0" :precision="2" :step="1" controls-position="right" placeholder="0.00" class="w-full amount-input" />
            </el-form-item>
            <el-form-item label="币种">
              <el-select v-model="form.currency" class="w-full">
                <el-option v-for="c in currencies" :key="c" :label="c" :value="c" />
              </el-select>
            </el-form-item>
            <el-form-item label="分类">
              <el-select v-model="form.category_id" clearable placeholder="未分类" class="w-full">
                <el-option v-for="c in dialogCats" :key="c.id" :label="c.name" :value="c.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="日期">
              <el-date-picker v-model="form.transaction_at" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" :clearable="false" class="w-full" />
            </el-form-item>
          </div>
          <el-form-item v-if="form.type === 'refund'" label="关联的原支出（必选）">
            <el-select v-model="form.refund_of_id" filterable clearable placeholder="选择要退款的原支出" class="w-full">
              <el-option v-for="o in expenseOptions" :key="o.id" :label="`${o.transaction_date} · ${o.note || o.category_name} · ${Number(o.amount).toFixed(2)} ${o.currency}`" :value="o.id" />
            </el-select>
            <div class="muted small mt-6">退款金额不能超过原支出累计可退款余额，且币种必须与原支出一致。</div>
          </el-form-item>
          <el-form-item label="备注">
            <el-input v-model="form.note" maxlength="255" show-word-limit placeholder="用途、商户或说明" />
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="dialogVisible = false">取消</el-button>
          <el-button type="primary" :loading="saving" @click="submitForm">保存</el-button>
        </template>
      </el-dialog>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ElMessageBox } from 'element-plus'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '../api/http'
import { useAuthStore } from '../stores/auth'
import { useLedgerStore } from '../stores/ledger'
import { CURRENCY_CODES, addDays, dateStr, fmtMoney, fmtSigned, todayStr, typeLabel } from '../utils/format'
import { showError, showSuccess, showWarn } from '../utils/ui'

const route = useRoute()
const router = useRouter()
const ledgerStore = useLedgerStore()

const currencies = CURRENCY_CODES
const isShared = computed(() => ledgerStore.isShared)
const isManager = computed(() => ['owner', 'admin'].includes(ledgerStore.myRole))

const filters = reactive({
  type: '',
  category_id: null as number | null,
  currency: '',
  created_by: null as number | null,
  keyword: '',
  include_deleted: false,
})
const dateRange = ref<[string, string] | null>(null)

const items = ref<any[]>([])
const total = ref(0)
const pageNo = ref(1)
const pageSize = ref(20)
const loading = ref(false)
const exporting = ref(false)

const expenseCats = ref<any[]>([])
const incomeCats = ref<any[]>([])
const members = ref<any[]>([])
const expenseOptions = ref<any[]>([])

const viewMode = ref<'list' | 'calendar'>('list')

// ---------- 数据加载 ----------
function buildParams(withPaging = true) {
  const p: any = { ledger_id: ledgerStore.currentId }
  if (filters.type) p.type = filters.type
  if (filters.category_id) p.category_id = filters.category_id
  if (filters.currency) p.currency = filters.currency
  if (filters.created_by) p.created_by = filters.created_by
  if (dateRange.value?.length === 2) {
    p.start_date = dateRange.value[0]
    p.end_date = dateRange.value[1]
  }
  if (filters.keyword.trim()) p.keyword = filters.keyword.trim()
  if (filters.include_deleted && isManager.value) p.include_deleted = true
  if (withPaging) {
    p.page = pageNo.value
    p.page_size = pageSize.value
  }
  return p
}

async function loadList() {
  if (!ledgerStore.currentId) return
  loading.value = true
  try {
    const data = await api.get('/transactions', buildParams(true))
    items.value = data.items || []
    total.value = data.total || 0
  } catch (e) {
    showError(e)
  } finally {
    loading.value = false
  }
}

async function loadBase() {
  if (!ledgerStore.currentId) return
  try {
    const tasks: Promise<any>[] = [
      api.get(`/ledgers/${ledgerStore.currentId}/categories`, { type: 'expense' }),
      api.get(`/ledgers/${ledgerStore.currentId}/categories`, { type: 'income' }),
    ]
    const [exp, inc] = await Promise.all(tasks)
    expenseCats.value = exp
    incomeCats.value = inc
    if (ledgerStore.isShared) {
      try {
        const data = await api.get(`/ledgers/${ledgerStore.currentId}/members`)
        members.value = data.members || []
      } catch {
        members.value = []
      }
    } else {
      members.value = []
    }
  } catch (e) {
    showError(e)
  }
}

function search() {
  pageNo.value = 1
  loadList()
}

function resetFilters() {
  filters.type = ''
  filters.category_id = null
  filters.currency = ''
  filters.created_by = null
  filters.keyword = ''
  filters.include_deleted = false
  dateRange.value = null
  pageNo.value = 1
  loadList()
}

function onLedgerChange() {
  resetFilters()
  loadBase()
  if (viewMode.value === 'calendar') loadCalendar()
}

// ---------- 权限 ----------
function canEdit(row: any): boolean {
  if (!ledgerStore.current) return false
  const role = ledgerStore.myRole
  const isCreator = row.created_by === myUserId.value
  if (isCreator) return ['owner', 'admin', 'member'].includes(role)
  if (role === 'owner') return true
  if (role === 'admin' && ledgerStore.perm.can_edit_others) return true
  return false
}

const authStore = useAuthStore()
const myUserId = computed(() => authStore.user?.id)

// ---------- 操作 ----------
function goDetail(row: any) {
  router.push(`/transactions/${row.id}`)
}

async function removeTx(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除这笔${typeLabel(row.type)} ${fmtMoney(row.amount, row.currency)} 吗？删除后可在“包含已删除账单”中恢复。`, '删除账单', {
      type: 'warning',
      confirmButtonText: '确认删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await api.delete(`/transactions/${row.id}`)
    showSuccess('账单已删除')
    await refreshAfterChange()
  } catch (e) {
    showError(e)
  }
}

async function restoreTx(row: any) {
  try {
    await api.post(`/transactions/${row.id}/restore`)
    showSuccess('账单已恢复')
    await refreshAfterChange()
  } catch (e) {
    showError(e)
  }
}

async function refreshAfterChange() {
  await loadList()
  if (viewMode.value === 'calendar') await loadCalendar()
}

async function exportCsv() {
  if (!ledgerStore.currentId) return
  exporting.value = true
  try {
    await api.download('/transactions/export', buildParams(false), `yellow_ledger_${ledgerStore.currentId}.csv`)
    showSuccess('导出成功')
  } catch (e) {
    showError(e)
  } finally {
    exporting.value = false
  }
}

// ---------- 新增 / 编辑 ----------
const dialogVisible = ref(false)
const saving = ref(false)
const isEdit = ref(false)
const editId = ref<number | null>(null)
const form = reactive<any>({
  type: 'expense',
  amount: null,
  currency: 'CNY',
  category_id: null,
  transaction_at: todayStr(),
  note: '',
  refund_of_id: null,
  _origDate: '',
  _iso: '',
})

const dialogCats = computed(() => (form.type === 'income' ? incomeCats.value : expenseCats.value))

watch(
  () => form.type,
  (t) => {
    const opts = t === 'income' ? incomeCats.value : expenseCats.value
    if (form.category_id && !opts.some((c) => c.id === form.category_id)) form.category_id = null
    if (t !== 'refund') form.refund_of_id = null
  },
)

async function loadExpenseOptions() {
  if (!ledgerStore.currentId) return
  try {
    const data = await api.get('/transactions', { ledger_id: ledgerStore.currentId, type: 'expense', page_size: 50 })
    expenseOptions.value = data.items || []
  } catch {
    expenseOptions.value = []
  }
}

function openCreate() {
  isEdit.value = false
  editId.value = null
  Object.assign(form, {
    type: 'expense',
    amount: null,
    currency: ledgerStore.current?.base_currency || 'CNY',
    category_id: null,
    transaction_at: todayStr(),
    note: '',
    refund_of_id: null,
    _origDate: '',
    _iso: '',
  })
  dialogVisible.value = true
}

function openEdit(row: any) {
  isEdit.value = true
  editId.value = row.id
  Object.assign(form, {
    type: row.type,
    amount: Number(row.amount),
    currency: row.currency,
    category_id: row.category_id || null,
    transaction_at: row.transaction_date,
    note: row.note || '',
    refund_of_id: row.refund_of_id || null,
    _origDate: row.transaction_date,
    _iso: row.transaction_at,
  })
  dialogVisible.value = true
}

async function submitForm() {
  if (form.amount === null || form.amount === undefined || Number(form.amount) <= 0) {
    showWarn('请输入大于 0 的金额')
    return
  }
  if (form.type === 'refund' && !form.refund_of_id) {
    showWarn('退款必须选择关联的原支出账单')
    return
  }
  const when = isEdit.value && form.transaction_at === form._origDate && form._iso ? form._iso : form.transaction_at
  const payload = {
    type: form.type,
    amount: String(form.amount),
    currency: form.currency,
    category_id: form.category_id || null,
    transaction_at: when,
    note: form.note || '',
    refund_of_id: form.type === 'refund' ? form.refund_of_id : null,
  }
  saving.value = true
  try {
    if (isEdit.value && editId.value) {
      await api.put(`/transactions/${editId.value}`, payload)
      showSuccess('账单已更新')
    } else {
      await api.post('/transactions', payload, { ledger_id: ledgerStore.currentId })
      showSuccess('账单已保存')
    }
    dialogVisible.value = false
    await refreshAfterChange()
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

// ---------- 日历 ----------
const now = new Date()
const calYear = ref(now.getFullYear())
const calMonth = ref(now.getMonth() + 1)
const calMonthStr = ref(`${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`)
const calLoading = ref(false)
const calMap = ref<Record<string, any>>({})

const weekHeaders = computed(() => {
  const monFirst = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']
  const sunFirst = ['周日', '周一', '周二', '周三', '周四', '周五', '周六']
  return ledgerStore.current?.week_start_day === 0 ? sunFirst : monFirst
})

watch(calMonthStr, (v) => {
  if (!v) return
  const [y, m] = v.split('-').map(Number)
  calYear.value = y
  calMonth.value = m
  loadCalendar()
})

async function loadCalendar() {
  if (!ledgerStore.currentId) return
  calLoading.value = true
  try {
    const data = await api.get('/transactions/calendar', {
      ledger_id: ledgerStore.currentId,
      year: calYear.value,
      month: calMonth.value,
    })
    const map: Record<string, any> = {}
    for (const d of data.days || []) map[d.date] = d
    calMap.value = map
  } catch (e) {
    showError(e)
  } finally {
    calLoading.value = false
  }
}

const calendarCells = computed(() => {
  const y = calYear.value
  const m = calMonth.value
  const first = new Date(y, m - 1, 1)
  const startWeekday = ledgerStore.current?.week_start_day === 0 ? 0 : 1
  const offset = (first.getDay() - startWeekday + 7) % 7
  const daysInMonth = new Date(y, m, 0).getDate()
  const today = todayStr()
  const cells: any[] = []
  for (let i = 0; i < offset; i++) cells.push({ day: null })
  for (let d = 1; d <= daysInMonth; d++) {
    const key = `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`
    const data = calMap.value[key]
    const base = ledgerStore.current?.base_currency || 'CNY'
    let entries: any[] = []
    if (data?.by_currency) {
      entries = Object.entries(data.by_currency).map(([currency, v]: any) => ({
        currency,
        net: Number(v.income) - Number(v.net_expense ?? Number(v.expense) - Number(v.refund)),
        netExpense: Number(v.net_expense ?? Number(v.expense) - Number(v.refund)),
      }))
      entries.sort((a, b) => (a.currency === base ? -1 : 0) - (b.currency === base ? -1 : 0))
    }
    cells.push({ day: d, key, data, entries, isToday: key === today })
  }
  return cells
})

function pickDay(cell: any) {
  dateRange.value = [cell.key, cell.key]
  viewMode.value = 'list'
  pageNo.value = 1
  loadList()
}

function onViewChange(v: any) {
  if (v === 'calendar') loadCalendar()
  else loadList()
}

// ---------- 初始化与联动 ----------
watch(
  () => ledgerStore.currentId,
  () => {
    if (ledgerStore.currentId) {
      resetFilters()
      loadBase()
      if (viewMode.value === 'calendar') loadCalendar()
    }
  },
)

watch(
  () => ledgerStore.current?.base_currency,
  () => {
    loadBase()
    loadList()
  },
)

onMounted(async () => {
  if (!ledgerStore.currentId) return
  await loadBase()
  await loadList()
  loadExpenseOptions()
  if (route.query.new === '1' && ledgerStore.perm.can_add_transaction) {
    openCreate()
    router.replace({ path: route.path, query: {} })
  }
})
</script>

<style scoped>
.filter-grid {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
}

.filter-grid > .el-select {
  width: 106px;
  flex: 0 0 106px;
}

.filter-grid > .el-input {
  width: 140px;
  flex: 1 1 130px;
}

.date-range {
  width: 236px !important;
  flex: 0 0 236px;
}

.op-btns {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  flex-wrap: nowrap;
  white-space: nowrap;
}

.op-btns :deep(.el-button) {
  margin-left: 0;
  padding: 4px 5px;
}

.filter-actions {
  gap: 8px;
  margin-left: auto;
}

.ml-6 {
  margin-left: 6px;
}

.mt-6 {
  margin-top: 6px;
}

.deleted-text {
  text-decoration: line-through;
  color: var(--yl-muted);
}

.tx-cards {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.tx-card {
  border: 1px solid var(--yl-line);
  border-radius: 12px;
  padding: 10px 12px;
  background: #fffdf8;
}

.tx-card.is-deleted {
  opacity: 0.72;
}

.tx-note {
  font-size: 13px;
  color: #5e5543;
  word-break: break-all;
}

.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 14px;
}

/* 日历 */
.cal-head {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  text-align: center;
  font-size: 12px;
  color: var(--yl-muted);
  padding-bottom: 6px;
}

.cal-grid {
  display: grid;
  grid-template-columns: repeat(7, 1fr);
  gap: 6px;
}

.cal-cell {
  min-height: 84px;
  border-radius: 10px;
  border: 1px solid var(--yl-line);
  background: #fffdf8;
  padding: 6px;
  cursor: pointer;
  transition: all 0.15s;
  overflow: hidden;
}

.cal-cell:hover:not(.blank) {
  border-color: #ecc85a;
  background: #fff8e2;
}

.cal-cell.blank {
  border: none;
  background: transparent;
  cursor: default;
}

.cal-cell.today {
  border-color: #e5a700;
  box-shadow: inset 0 0 0 1px #e5a700;
}

.cal-day {
  font-size: 12px;
  font-weight: 700;
  color: #6b5f49;
  margin-bottom: 2px;
}

.cal-entries {
  display: flex;
  flex-direction: column;
  gap: 1px;
}

.cal-entry {
  font-size: 11px;
  font-weight: 700;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
  font-variant-numeric: tabular-nums;
}

.cal-count {
  font-size: 11px;
  color: var(--yl-muted);
}

.dialog-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}

.w-full {
  width: 100%;
}

@media (max-width: 768px) {
  .filter-grid > .el-select {
    flex: 1 1 calc(50% - 5px);
    width: auto;
    min-width: 0;
  }

  .filter-grid > .el-input {
    flex: 1 1 100%;
    width: 100%;
  }

  .date-range {
    flex: 1 1 100%;
    width: 100% !important;
    min-width: 0;
  }

  .filter-actions {
    flex: 1 1 100%;
    margin-left: 0;
  }

  .filter-actions .el-button {
    flex: 1;
  }

  .cal-cell {
    min-height: 64px;
    padding: 4px;
  }

  .cal-entry {
    font-size: 10px;
  }

  .dialog-grid {
    grid-template-columns: 1fr;
  }

  .pager {
    justify-content: center;
  }
}
</style>
