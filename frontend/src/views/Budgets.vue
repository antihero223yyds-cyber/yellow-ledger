<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">预算管理</h2>
        <div class="page-sub">按日 / 周 / 月 / 自定义周期设置总预算或分类预算；分类预算是总预算的子维度，不会重复累加到总支出。</div>
      </div>
      <div class="flex" v-if="ledgerStore.current">
        <el-date-picker v-model="targetDate" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" :clearable="false" size="default" style="width: 150px" @change="loadOverview" />
        <el-button v-if="canManage" type="primary" @click="openCreate"><el-icon><Plus /></el-icon>新建预算</el-button>
      </div>
    </div>

    <div v-if="!ledgerStore.current" class="card">
      <el-empty description="请先创建或加入账本"><el-button type="primary" @click="router.push('/ledgers')">账本管理</el-button></el-empty>
    </div>

    <template v-else>
      <!-- 预算执行总览 -->
      <div class="card" v-loading="loading">
        <div class="card-title">
          <span>预算执行（{{ targetDate }}）</span>
          <div class="flex wrap" style="gap: 6px">
            <span class="chip">正常 {{ counts.normal || 0 }}</span>
            <span class="chip chip-yellow">接近上限 {{ counts.yellow || 0 }}</span>
            <span class="chip chip-orange">预警 {{ counts.orange || 0 }}</span>
            <span class="chip chip-red">已超支 {{ counts.exceeded || 0 }}</span>
          </div>
        </div>

        <div v-if="!overview?.items?.length" class="empty-tip">
          这一天没有生效中的预算。
          <div v-if="canManage" class="mt-8">
            <el-button size="small" type="primary" plain @click="openCreate">设置第一个预算</el-button>
          </div>
          <div v-else class="mt-8 small">只有账本所有者或管理员可以设置预算。</div>
        </div>

        <div v-else class="budget-grid">
          <div v-for="b in overview.items" :key="b.id" class="budget-card" :class="'bc-' + b.status">
            <div class="flex between">
              <div class="flex" style="gap: 6px">
                <strong>{{ b.category_name }}</strong>
                <el-tag size="small" effect="plain" type="info">{{ budgetPeriodLabel(b.period_type) }}</el-tag>
              </div>
              <span class="b-status" :class="budgetStatusClass(b.status)">{{ budgetStatusLabel(b.status) }}</span>
            </div>
            <div class="muted small mt-6">{{ b.period_start }} ~ {{ b.period_end }} · {{ b.currency }} · 已过 {{ b.elapsed_days }}/{{ b.total_days }} 天</div>
            <el-progress
              :percentage="Math.min(100, Number(b.usage_percent))"
              :stroke-width="10"
              :show-text="false"
              :color="progressColor(b.status)"
              class="mt-12"
            />
            <div class="flex between mt-8">
              <span class="money usage-num" :class="statusTextClass(b.status)">{{ b.usage_percent }}%</span>
              <span class="muted small">已用 {{ fmtMoney(b.spent, b.currency) }} / {{ fmtMoney(b.amount, b.currency) }}</span>
            </div>
            <div class="budget-foot mt-8">
              <span v-if="Number(b.remaining) >= 0">剩余 <strong class="money">{{ fmtMoney(b.remaining, b.currency) }}</strong></span>
              <span v-else class="text-expense">已超支 <strong class="money">{{ fmtMoney(Math.abs(Number(b.remaining)), b.currency) }}</strong></span>
              <span v-if="b.forecast" class="muted small">
                · 预计本周期支出 <strong class="money" :class="b.forecast.projected_exceed ? 'text-expense' : ''">{{ fmtMoney(b.forecast.projected_spent, b.currency) }}</strong>
                （{{ b.forecast.projected_exceed ? '可能超支' : '预计在预算内' }}）
              </span>
              <span v-else class="muted small">· 周期刚开始或暂无消费，暂不预测</span>
            </div>
          </div>
        </div>
        <div v-if="overview?.items?.length" class="muted small mt-12">预测口径：按当前周期已过天数的日均净支出线性推算至周期结束，仅供参考。预警阈值默认 80%（黄色），90%（橙色），100% 及以上为超支（红色）。</div>
      </div>

      <!-- 全部预算规则 -->
      <div class="card mt-16">
        <div class="card-title">
          <span>全部预算规则</span>
          <span class="muted small">共 {{ budgets.length }} 条</span>
        </div>
        <div v-if="!budgets.length" class="empty-tip">尚未创建任何预算规则</div>
        <template v-else>
          <el-table class="hide-mobile" :data="budgets" size="small">
            <el-table-column label="预算对象" min-width="110">
              <template #default="{ row }"><strong>{{ row.category_name }}</strong></template>
            </el-table-column>
            <el-table-column label="周期" min-width="170">
              <template #default="{ row }">
                {{ budgetPeriodLabel(row.period_type) }} ·
                {{ row.start_date }} 起
                <template v-if="row.end_date"> 至 {{ row.end_date }}</template>
                <template v-else>（循环）</template>
              </template>
            </el-table-column>
            <el-table-column label="预算金额" align="right" min-width="120">
              <template #default="{ row }"><span class="money">{{ fmtMoney(row.amount, row.currency) }}</span> {{ row.currency }}</template>
            </el-table-column>
            <el-table-column label="预警阈值" width="90" align="center">
              <template #default="{ row }">{{ row.warning_threshold }}%</template>
            </el-table-column>
            <el-table-column label="提醒" width="80" align="center">
              <template #default="{ row }">
                <el-tag size="small" :type="row.alert_enabled ? 'success' : 'info'" effect="plain">{{ row.alert_enabled ? '开启' : '关闭' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column v-if="canManage" label="操作" width="120" align="right">
              <template #default="{ row }">
                <el-button text type="primary" size="small" @click="openEdit(row)">编辑</el-button>
                <el-button text type="danger" size="small" @click="removeBudget(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
          <div class="show-mobile b-cards">
            <div v-for="row in budgets" :key="row.id" class="b-row-card">
              <div class="flex between">
                <strong>{{ row.category_name }} · {{ budgetPeriodLabel(row.period_type) }}</strong>
                <span class="money">{{ fmtMoney(row.amount, row.currency) }} {{ row.currency }}</span>
              </div>
              <div class="muted small mt-6">{{ row.start_date }} 起{{ row.end_date ? ' 至 ' + row.end_date : '（循环生效）' }} · 阈值 {{ row.warning_threshold }}% · 提醒{{ row.alert_enabled ? '开启' : '关闭' }}</div>
              <div v-if="canManage" class="flex mt-6" style="justify-content: flex-end">
                <el-button text type="primary" size="small" @click="openEdit(row)">编辑</el-button>
                <el-button text type="danger" size="small" @click="removeBudget(row)">删除</el-button>
              </div>
            </div>
          </div>
        </template>
      </div>

      <!-- 新建 / 编辑弹窗 -->
      <el-dialog v-model="dialogVisible" :title="editingId ? '编辑预算' : '新建预算'" width="540px" destroy-on-close>
        <el-form label-position="top">
          <div class="dlg-grid">
            <el-form-item label="预算对象">
              <el-select v-model="form.category_id" class="w-full" placeholder="总预算">
                <el-option label="总预算（全部支出）" :value="null" />
                <el-option v-for="c in expenseCats" :key="c.id" :label="`分类：${c.name}`" :value="c.id" />
              </el-select>
            </el-form-item>
            <el-form-item label="周期类型">
              <el-select v-model="form.period_type" class="w-full">
                <el-option label="每日" value="day" />
                <el-option label="每周" value="week" />
                <el-option label="每月" value="month" />
                <el-option label="自定义区间" value="custom" />
              </el-select>
            </el-form-item>
            <el-form-item label="预算金额">
              <el-input-number v-model="form.amount" :min="0" :precision="2" :step="100" controls-position="right" class="w-full" placeholder="0.00" />
            </el-form-item>
            <el-form-item label="币种（按币种隔离统计）">
              <el-select v-model="form.currency" class="w-full">
                <el-option v-for="c in currencies" :key="c" :label="c" :value="c" />
              </el-select>
            </el-form-item>
            <el-form-item :label="form.period_type === 'custom' ? '开始日期' : '生效起始日'">
              <el-date-picker v-model="form.start_date" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" :clearable="false" class="w-full" />
            </el-form-item>
            <el-form-item :label="form.period_type === 'custom' ? '结束日期（必填）' : '结束日期（可留空）'">
              <el-date-picker v-model="form.end_date" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" :clearable="true" placeholder="留空表示循环生效" class="w-full" />
            </el-form-item>
          </div>
          <div class="muted small mb-12">
            <template v-if="form.period_type === 'custom'">自定义区间必须填写结束日期，且与已有同维度预算不能重叠。</template>
            <template v-else>每日/每周/每月预算默认从起始日起循环生效；若填写结束日期，则只对该单个完整周期生效（周预算需对齐账本周起始日，月预算需覆盖完整自然月）。</template>
          </div>
          <el-form-item label="预警阈值（预算使用率达到该比例时提醒，50% - 99%）">
            <div class="flex" style="width: 100%">
              <el-slider v-model="form.warning_threshold" :min="50" :max="99" :step="1" style="flex: 1" />
              <span class="threshold-val">{{ form.warning_threshold }}%</span>
            </div>
          </el-form-item>
          <el-form-item label="预算预警通知">
            <el-switch v-model="form.alert_enabled" active-text="开启提醒" inactive-text="关闭提醒" />
          </el-form-item>
        </el-form>
        <template #footer>
          <el-button @click="dialogVisible = false">取消</el-button>
          <el-button type="primary" :loading="saving" @click="submitBudget">保存</el-button>
        </template>
      </el-dialog>
    </template>
  </div>
</template>

<script setup lang="ts">
import { ElMessageBox } from 'element-plus'
import { computed, onMounted, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/http'
import { useLedgerStore } from '../stores/ledger'
import {
  CURRENCY_CODES,
  budgetPeriodLabel,
  budgetStatusClass,
  budgetStatusLabel,
  fmtMoney,
  todayStr,
} from '../utils/format'
import { showError, showSuccess, showWarn } from '../utils/ui'

const router = useRouter()
const ledgerStore = useLedgerStore()
const currencies = CURRENCY_CODES

const targetDate = ref(todayStr())
const overview = ref<any>(null)
const budgets = ref<any[]>([])
const expenseCats = ref<any[]>([])
const loading = ref(false)

const canManage = computed(() => !!ledgerStore.perm.can_manage_budget)
const counts = computed(() => overview.value?.status_counts || {})

function progressColor(status: string): string {
  return ({ normal: '#1fa97a', yellow: '#e5a700', orange: '#f08c2e', exceeded: '#e5544b' } as any)[status] || '#1fa97a'
}

function statusTextClass(status: string): string {
  return ({ normal: '', yellow: 'st-yellow', orange: 'st-orange', exceeded: 'text-expense' } as any)[status] || ''
}

async function loadOverview() {
  if (!ledgerStore.currentId) return
  overview.value = await api.get('/budgets/overview', { ledger_id: ledgerStore.currentId, target_date: targetDate.value })
}

async function loadAll() {
  if (!ledgerStore.currentId) return
  loading.value = true
  try {
    const [ov, list, cats] = await Promise.all([
      api.get('/budgets/overview', { ledger_id: ledgerStore.currentId, target_date: targetDate.value }),
      api.get('/budgets', { ledger_id: ledgerStore.currentId }),
      api.get(`/ledgers/${ledgerStore.currentId}/categories`, { type: 'expense', include_inactive: true }),
    ])
    overview.value = ov
    budgets.value = list || []
    expenseCats.value = (cats || []).filter((c: any) => c.is_active)
  } catch (e) {
    showError(e)
  } finally {
    loading.value = false
  }
}

// ---------- 新建 / 编辑 ----------
const dialogVisible = ref(false)
const saving = ref(false)
const editingId = ref<number | null>(null)
const form = reactive<any>({
  category_id: null,
  period_type: 'month',
  amount: null,
  currency: 'CNY',
  start_date: todayStr(),
  end_date: null,
  warning_threshold: 80,
  alert_enabled: true,
})

function openCreate() {
  editingId.value = null
  Object.assign(form, {
    category_id: null,
    period_type: 'month',
    amount: null,
    currency: ledgerStore.current?.base_currency || 'CNY',
    start_date: targetDate.value || todayStr(),
    end_date: null,
    warning_threshold: 80,
    alert_enabled: true,
  })
  dialogVisible.value = true
}

function openEdit(row: any) {
  editingId.value = row.id
  Object.assign(form, {
    category_id: row.category_id ?? null,
    period_type: row.period_type,
    amount: Number(row.amount),
    currency: row.currency,
    start_date: row.start_date,
    end_date: row.end_date || null,
    warning_threshold: row.warning_threshold,
    alert_enabled: !!row.alert_enabled,
  })
  dialogVisible.value = true
}

async function submitBudget() {
  if (form.amount === null || form.amount === undefined || Number(form.amount) <= 0) {
    showWarn('请输入大于 0 的预算金额')
    return
  }
  if (!form.start_date) {
    showWarn('请选择开始日期')
    return
  }
  if (form.period_type === 'custom' && !form.end_date) {
    showWarn('自定义区间必须填写结束日期')
    return
  }
  const payload = {
    category_id: form.category_id ?? null,
    period_type: form.period_type,
    amount: String(form.amount),
    currency: form.currency,
    start_date: form.start_date,
    end_date: form.end_date || null,
    warning_threshold: Number(form.warning_threshold),
    alert_enabled: !!form.alert_enabled,
  }
  saving.value = true
  try {
    if (editingId.value) {
      await api.put(`/budgets/${editingId.value}`, payload)
      showSuccess('预算已更新')
    } else {
      await api.post('/budgets', { ...payload, ledger_id: ledgerStore.currentId })
      showSuccess('预算已创建')
    }
    dialogVisible.value = false
    await loadAll()
  } catch (e) {
    showError(e)
  } finally {
    saving.value = false
  }
}

async function removeBudget(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除预算「${row.category_name} · ${budgetPeriodLabel(row.period_type)}」吗？`, '删除预算', {
      type: 'warning',
      confirmButtonText: '删除',
      cancelButtonText: '取消',
    })
  } catch {
    return
  }
  try {
    await api.delete(`/budgets/${row.id}`)
    showSuccess('预算已删除')
    await loadAll()
  } catch (e) {
    showError(e)
  }
}

watch(
  () => ledgerStore.currentId,
  () => {
    targetDate.value = todayStr()
    loadAll()
  },
)

onMounted(loadAll)
</script>

<style scoped>
.chip-yellow {
  background: #fff3c4;
  color: #8a6400;
}

.chip-orange {
  background: #ffe9d2;
  color: #b35a00;
}

.chip-red {
  background: #ffe1dd;
  color: #b3261e;
}

.budget-grid {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(330px, 1fr));
  gap: 12px;
}

.budget-card {
  border: 1px solid var(--yl-line);
  border-radius: 14px;
  padding: 14px 16px;
  background: #fffdf8;
}

.budget-card.bc-exceeded {
  background: #fff8f6;
  border-color: #f5c7c2;
}

.budget-card.bc-orange {
  background: #fffaf2;
  border-color: #f3d6ad;
}

.b-status {
  font-size: 12px;
  font-weight: 600;
  padding: 2px 9px;
  border-radius: 999px;
  white-space: nowrap;
}

.b-status.budget-normal {
  background: #e8f8f1;
  color: #12805c;
}

.b-status.budget-yellow {
  background: #fff6cc;
  color: #8a6400;
}

.b-status.budget-orange {
  background: #ffefdc;
  color: #b35a00;
}

.b-status.budget-exceeded {
  background: #ffe5e2;
  color: #b3261e;
}

.usage-num {
  font-size: 18px;
}

.st-yellow {
  color: #a57900;
}

.st-orange {
  color: #c56100;
}

.budget-foot {
  font-size: 13px;
  line-height: 1.6;
  word-break: break-word;
}

.b-cards {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.b-row-card {
  border: 1px solid var(--yl-line);
  border-radius: 12px;
  padding: 10px 12px;
  background: #fffdf8;
}

.dlg-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 0 12px;
}

.w-full {
  width: 100%;
}

.threshold-val {
  width: 48px;
  text-align: right;
  font-weight: 700;
  color: #8a6400;
}

@media (max-width: 768px) {
  .budget-grid {
    grid-template-columns: 1fr;
  }

  .dlg-grid {
    grid-template-columns: 1fr;
  }
}
</style>
