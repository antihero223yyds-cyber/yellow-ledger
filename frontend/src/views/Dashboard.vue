<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">你好，{{ auth.user?.username }} 👋</h2>
        <div class="page-sub">
          {{ ledgerStore.current ? `${ledgerStore.current.name} · ${ledgerStore.isShared ? '共享账本' : '个人账本'} · ${roleLabel(ledgerStore.myRole)}` : '还没有可用账本' }}
        </div>
      </div>
      <div class="flex">
        <el-radio-group v-model="preset" size="small" @change="loadAll">
          <el-radio-button value="month">本月</el-radio-button>
          <el-radio-button value="last_month">上月</el-radio-button>
          <el-radio-button value="last30">近 30 天</el-radio-button>
        </el-radio-group>
      </div>
    </div>

    <div v-if="!ledgerStore.current" class="card">
      <el-empty description="还没有账本，去创建或加入一个吧">
        <el-button type="primary" @click="router.push('/ledgers')">前往账本管理</el-button>
      </el-empty>
    </div>

    <template v-else>
      <!-- 核心指标 -->
      <div class="metric-grid" v-loading="loadingOverview">
        <div class="metric highlight">
          <div class="label">{{ presetLabel }}净支出（支出 - 退款）</div>
          <div class="value">{{ fmtMoney(overview?.net_expense, cur) }}</div>
          <div class="sub">共 {{ overview?.transaction_count ?? 0 }} 笔 · 日均 {{ fmtMoney(overview?.avg_daily_net_expense, cur) }}</div>
        </div>
        <div class="metric">
          <div class="label">收入</div>
          <div class="value amount-income">{{ fmtMoney(overview?.income, cur) }}</div>
          <div class="sub">{{ overview?.start_date }} ~ {{ overview?.end_date }}</div>
        </div>
        <div class="metric">
          <div class="label">支出 / 退款</div>
          <div class="value">{{ fmtMoney(overview?.expense, cur) }}</div>
          <div class="sub">退款 {{ fmtMoney(overview?.refund, cur) }}</div>
        </div>
        <div class="metric">
          <div class="label">结余</div>
          <div class="value" :class="Number(overview?.balance || 0) >= 0 ? 'amount-income' : 'amount-expense'">{{ fmtMoney(overview?.balance, cur) }}</div>
          <div class="sub">收入 - 净支出</div>
        </div>
      </div>

      <el-alert
        v-if="overview?.missing_rates?.length"
        class="mt-12"
        type="warning"
        :closable="false"
        show-icon
        :title="`部分币种缺少汇率，未计入以上合计：${overview.missing_rates.map((m: any) => `${m.base}→${m.quote}`).join('、')}。可在管理后台维护汇率。`"
      />

      <!-- 快捷操作 -->
      <div class="quick-grid mt-16">
        <button class="quick-item primary" type="button" @click="router.push('/smart-entry')">
          <el-icon :size="22"><MagicStick /></el-icon>
          <div><strong>智能记账</strong><small>一句话记多笔</small></div>
        </button>
        <button class="quick-item" type="button" @click="router.push({ path: '/transactions', query: { new: '1' } })">
          <el-icon :size="22"><Plus /></el-icon>
          <div><strong>手动记一笔</strong><small>精确录入</small></div>
        </button>
        <button class="quick-item" type="button" @click="router.push('/budgets')">
          <el-icon :size="22"><Wallet /></el-icon>
          <div><strong>预算管理</strong><small>控制消费</small></div>
        </button>
        <button class="quick-item" type="button" @click="router.push('/assistant')">
          <el-icon :size="22"><ChatDotRound /></el-icon>
          <div><strong>AI 财务助手</strong><small>问本月花了多少</small></div>
        </button>
      </div>

      <div class="dash-grid mt-16">
        <!-- 趋势图 -->
        <div class="card">
          <div class="card-title">
            <span>近 14 天收支趋势</span>
            <el-button link type="primary" size="small" @click="router.push('/statistics')">查看统计</el-button>
          </div>
          <e-chart :option="trendOption" height="250px" />
        </div>

        <!-- 预算进度 -->
        <div class="card">
          <div class="card-title">
            <span>预算进度</span>
            <el-button link type="primary" size="small" @click="router.push('/budgets')">管理预算</el-button>
          </div>
          <div v-if="!budgetItems.length" class="empty-tip">
            暂无生效中的预算
            <div class="mt-8" v-if="ledgerStore.perm.can_manage_budget">
              <el-button size="small" type="primary" plain @click="router.push('/budgets')">去设置预算</el-button>
            </div>
          </div>
          <div v-else class="budget-list">
            <div v-for="b in budgetItems.slice(0, 4)" :key="b.id" class="budget-row">
              <div class="flex between">
                <span class="b-name">{{ b.category_name }} <span class="muted small">{{ b.currency }}</span></span>
                <span class="b-status" :class="budgetStatusClass(b.status)">{{ budgetStatusLabel(b.status) }}</span>
              </div>
              <el-progress
                :percentage="Math.min(100, Number(b.usage_percent))"
                :stroke-width="8"
                :show-text="false"
                :color="progressColor(b.status)"
                class="mt-8"
              />
              <div class="flex between mt-8 small">
                <span class="muted">已用 {{ fmtMoney(b.spent, b.currency) }} / {{ fmtMoney(b.amount, b.currency) }}</span>
                <span :class="Number(b.remaining) < 0 ? 'amount-expense' : 'muted'">
                  {{ Number(b.remaining) < 0 ? `超支 ${fmtMoney(Math.abs(Number(b.remaining)), b.currency)}` : `剩余 ${fmtMoney(b.remaining, b.currency)}` }}
                </span>
              </div>
            </div>
          </div>
        </div>
      </div>

      <!-- 最近账单 -->
      <div class="card mt-16">
        <div class="card-title">
          <span>最近账单</span>
          <el-button link type="primary" size="small" @click="router.push('/transactions')">全部账单</el-button>
        </div>
        <div v-if="!recent.length" class="empty-tip">
          还没有账单，试试用一句话记第一笔：
          <span class="link" @click="router.push('/smart-entry')">「早餐5元，午餐20元」</span>
        </div>
        <div v-else class="recent-list">
          <div v-for="t in recent" :key="t.id" class="recent-row" @click="router.push(`/transactions/${t.id}`)">
            <span class="cat-dot" :style="{ background: t.category_color }">
              <el-icon :size="15" color="#fff"><component :is="resolveIcon(t.category_icon)" /></el-icon>
            </span>
            <div class="grow">
              <div class="r-title">{{ t.note || t.category_name }}</div>
              <div class="muted small">{{ t.transaction_date }} · {{ t.category_name }} · {{ t.creator_name }}</div>
            </div>
            <div class="money r-amount" :class="'text-' + t.type">
              {{ t.type === 'expense' ? '-' : t.type === 'income' ? '+' : '+' }}{{ fmtMoney(t.amount, t.currency) }}
            </div>
          </div>
        </div>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/http'
import EChart from '../components/EChart.vue'
import { useAuthStore } from '../stores/auth'
import { useLedgerStore } from '../stores/ledger'
import { addDays, budgetStatusClass, budgetStatusLabel, dateStr, fmtMoney, roleLabel, todayStr } from '../utils/format'
import { resolveIcon } from '../utils/icons'

const router = useRouter()
const auth = useAuthStore()
const ledgerStore = useLedgerStore()

const preset = ref<'month' | 'last_month' | 'last30'>('month')
const loadingOverview = ref(false)
const overview = ref<any>(null)
const budgetItems = ref<any[]>([])
const recent = ref<any[]>([])
const trendPoints = ref<any[]>([])

const cur = computed(() => overview.value?.currency || ledgerStore.current?.base_currency || 'CNY')
const presetLabel = computed(() => ({ month: '本月', last_month: '上月', last30: '近 30 天' }[preset.value]))

function rangeOf(presetVal: string): { start: string; end: string } {
  const now = new Date()
  if (presetVal === 'last_month') {
    const first = new Date(now.getFullYear(), now.getMonth() - 1, 1)
    const last = new Date(now.getFullYear(), now.getMonth(), 0)
    return { start: dateStr(first), end: dateStr(last) }
  }
  if (presetVal === 'last30') {
    return { start: dateStr(addDays(now, -29)), end: todayStr() }
  }
  const first = new Date(now.getFullYear(), now.getMonth(), 1)
  return { start: dateStr(first), end: todayStr() }
}

function progressColor(status: string): string {
  return ({ normal: '#1fa97a', yellow: '#e5a700', orange: '#f08c2e', exceeded: '#e5544b' } as any)[status] || '#1fa97a'
}

const trendOption = computed(() => {
  const labels = trendPoints.value.map((p: any) => p.label)
  const expenses = trendPoints.value.map((p: any) => Number(p.net_expense))
  const incomes = trendPoints.value.map((p: any) => Number(p.income))
  return {
    grid: { left: 8, right: 12, top: 30, bottom: 4, containLabel: true },
    tooltip: { trigger: 'axis', valueFormatter: (v: any) => `${cur.value} ${Number(v).toFixed(2)}` },
    legend: { top: 0, right: 0, itemWidth: 12, itemHeight: 8, textStyle: { color: '#8b806a', fontSize: 12 } },
    xAxis: {
      type: 'category',
      data: labels,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#eadfc8' } },
      axisLabel: { color: '#8b806a', fontSize: 11 },
    },
    yAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: '#f3ead8', type: 'dashed' } },
      axisLabel: { color: '#8b806a', fontSize: 11 },
    },
    series: [
      {
        name: '净支出',
        type: 'bar',
        data: expenses,
        barMaxWidth: 16,
        itemStyle: { color: '#f6c945', borderRadius: [5, 5, 0, 0] },
      },
      {
        name: '收入',
        type: 'line',
        data: incomes,
        smooth: true,
        symbolSize: 6,
        lineStyle: { color: '#1fa97a', width: 2 },
        itemStyle: { color: '#1fa97a' },
      },
    ],
  }
})

async function loadAll() {
  const lid = ledgerStore.currentId
  if (!lid) return
  const { start, end } = rangeOf(preset.value)
  loadingOverview.value = true
  try {
    const [ov, budgetData, txData, trendData] = await Promise.all([
      api.get('/statistics/overview', { ledger_id: lid, start_date: start, end_date: end }),
      api.get('/budgets/overview', { ledger_id: lid }),
      api.get('/transactions', { ledger_id: lid, page_size: 5 }),
      api.get('/statistics/trend', {
        ledger_id: lid,
        granularity: 'day',
        start_date: dateStr(addDays(new Date(), -13)),
        end_date: todayStr(),
      }),
    ])
    overview.value = ov
    budgetItems.value = budgetData.items || []
    recent.value = txData.items || []
    trendPoints.value = trendData.points || []
  } catch (e) {
    /* 全局拦截器已处理致命错误，这里保持页面可重试 */
  } finally {
    loadingOverview.value = false
  }
}

watch(
  () => ledgerStore.currentId,
  () => loadAll(),
)

onMounted(loadAll)
</script>

<style scoped>
.quick-grid {
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  gap: 12px;
}

.quick-item {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 14px 16px;
  border-radius: 14px;
  border: 1px solid var(--yl-line);
  background: #fff;
  cursor: pointer;
  text-align: left;
  transition: all 0.15s;
  color: var(--yl-ink);
}

.quick-item:hover {
  transform: translateY(-1px);
  box-shadow: 0 8px 18px rgba(180, 140, 30, 0.12);
}

.quick-item.primary {
  background: linear-gradient(135deg, #ffe58f, #f9d25a);
  border-color: #f0c545;
}

.quick-item strong {
  display: block;
  font-size: 14px;
}

.quick-item small {
  color: #8a7b55;
  font-size: 12px;
}

.dash-grid {
  display: grid;
  grid-template-columns: 1.35fr 1fr;
  gap: 16px;
}

.budget-list {
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.b-name {
  font-weight: 600;
  font-size: 13px;
}

.b-status {
  font-size: 12px;
  font-weight: 600;
  padding: 1px 8px;
  border-radius: 999px;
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

.recent-list {
  display: flex;
  flex-direction: column;
}

.recent-row {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 11px 4px;
  border-bottom: 1px dashed var(--yl-line);
  cursor: pointer;
}

.recent-row:last-child {
  border-bottom: none;
}

.recent-row:hover {
  background: #fffaf0;
  border-radius: 10px;
}

.cat-dot {
  width: 32px;
  height: 32px;
  border-radius: 10px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.r-title {
  font-size: 14px;
  font-weight: 600;
}

.r-amount {
  font-size: 15px;
}

@media (max-width: 1024px) {
  .dash-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 768px) {
  .quick-grid {
    grid-template-columns: repeat(2, 1fr);
    gap: 10px;
  }

  .quick-item {
    padding: 12px;
  }
}
</style>
