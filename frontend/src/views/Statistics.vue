<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">统计分析</h2>
        <div class="page-sub">净支出 = 支出 − 退款，结余 = 收入 − 净支出；多币种按明确汇率快照换算，缺失汇率时绝不假设为 1。</div>
      </div>
    </div>

    <div v-if="!ledgerStore.current" class="card">
      <el-empty description="请先创建或加入账本"><el-button type="primary" @click="router.push('/ledgers')">账本管理</el-button></el-empty>
    </div>

    <template v-else>
      <!-- 筛选条 -->
      <div class="card">
        <div class="flex between wrap" style="gap: 10px">
          <el-radio-group v-model="preset" size="small" @change="onPresetChange">
            <el-radio-button value="month">本月</el-radio-button>
            <el-radio-button value="last_month">上月</el-radio-button>
            <el-radio-button value="last7">近 7 天</el-radio-button>
            <el-radio-button value="last30">近 30 天</el-radio-button>
            <el-radio-button value="year">今年</el-radio-button>
          </el-radio-group>
          <div class="flex wrap" style="gap: 8px">
            <el-date-picker v-model="range" type="daterange" value-format="YYYY-MM-DD" range-separator="至" start-placeholder="开始日期" end-placeholder="结束日期" size="small" style="width: 250px" />
            <el-button size="small" type="primary" @click="customApply">查询</el-button>
            <el-select v-model="currency" size="small" style="width: 138px" @change="loadAll">
              <el-option :label="`默认（${ledgerStore.current?.base_currency}）`" value="" />
              <el-option v-for="c in currencies" :key="c" :label="`统计币种：${c}`" :value="c" />
            </el-select>
          </div>
        </div>
      </div>

      <el-alert
        v-if="allMissing.length"
        class="mt-12"
        type="warning"
        :closable="false"
        show-icon
        :title="`以下币种缺少可用汇率，未计入合计（已按原币种单独展示，不做三角换算）：${allMissing.map((m: any) => `${m.base}→${m.quote}`).join('、')}。可由平台管理员在「管理后台 → 汇率管理」维护。`"
      />
      <el-alert
        v-if="overview?.unconverted?.length"
        class="mt-12"
        type="info"
        :closable="false"
        show-icon
        :title="`未换算的原币种金额：${overview.unconverted.map((u: any) => `${u.currency} 净支出 ${u.net_expense}（${u.count} 笔）`).join('；')}`"
      />

      <!-- 核心指标 -->
      <div class="metric-grid mt-16" v-loading="loading">
        <div class="metric highlight">
          <div class="label">净支出（{{ currency || overview?.currency }}）</div>
          <div class="value">{{ fmtMoney(overview?.net_expense, cur) }}</div>
          <div class="sub">{{ overview?.start_date }} ~ {{ overview?.end_date }}</div>
        </div>
        <div class="metric">
          <div class="label">收入</div>
          <div class="value amount-income">{{ fmtMoney(overview?.income, cur) }}</div>
          <div class="sub">共 {{ overview?.transaction_count ?? 0 }} 笔</div>
        </div>
        <div class="metric">
          <div class="label">支出 / 退款</div>
          <div class="value">{{ fmtMoney(overview?.expense, cur) }}</div>
          <div class="sub">退款 {{ fmtMoney(overview?.refund, cur) }} · 日均净支出 {{ fmtMoney(overview?.avg_daily_net_expense, cur) }}</div>
        </div>
        <div class="metric">
          <div class="label">结余</div>
          <div class="value" :class="Number(overview?.balance || 0) >= 0 ? 'amount-income' : 'amount-expense'">{{ fmtMoney(overview?.balance, cur) }}</div>
          <div class="sub">收入 − 净支出</div>
        </div>
      </div>

      <!-- 趋势图 -->
      <div class="card mt-16">
        <div class="card-title">
          <span>收支趋势</span>
          <el-radio-group v-model="granularity" size="small" @change="loadTrend">
            <el-radio-button value="day">按日</el-radio-button>
            <el-radio-button value="week">按周</el-radio-button>
            <el-radio-button value="month">按月</el-radio-button>
          </el-radio-group>
        </div>
        <e-chart :option="trendOption" height="300px" />
      </div>

      <div class="stats-grid mt-16">
        <!-- 分类结构 -->
        <div class="card">
          <div class="card-title">
            <span>分类结构</span>
            <el-radio-group v-model="catType" size="small" @change="loadCategory">
              <el-radio-button value="expense">支出</el-radio-button>
              <el-radio-button value="income">收入</el-radio-button>
            </el-radio-group>
          </div>
          <div v-if="!category?.items?.length" class="empty-tip">该区间暂无{{ catType === 'expense' ? '支出' : '收入' }}数据</div>
          <div v-else class="cat-wrap">
            <e-chart :option="categoryOption" height="250px" class="cat-chart" />
            <div class="cat-list">
              <div v-for="i in category.items" :key="i.category_id ?? 'none'" class="cat-row">
                <span class="cat-name"><span class="dot" :style="{ background: i.color }"></span>{{ i.category_name }}</span>
                <span class="muted small">{{ i.count }} 笔</span>
                <span class="money">{{ fmtMoney(i.amount, cur) }}</span>
                <span class="share">{{ i.share_percent }}%</span>
              </div>
            </div>
          </div>
        </div>

        <!-- 周期对比 -->
        <div class="card">
          <div class="card-title">
            <span>周期对比</span>
            <el-select v-model="compareMode" size="small" style="width: 150px" @change="loadComparison">
              <el-option label="等长上期对比" value="custom" />
              <el-option label="周环比" value="week" />
              <el-option label="月环比" value="month" />
              <el-option label="年同比" value="year" />
            </el-select>
          </div>
          <div v-if="!comparison" class="empty-tip">暂无对比数据</div>
          <template v-else>
            <div class="muted small mb-12">
              本期 {{ comparison.current.start_date }} ~ {{ comparison.current.end_date }}
              vs 上期 {{ comparison.previous.start_date }} ~ {{ comparison.previous.end_date }}
            </div>
            <div v-for="row in compareRows" :key="row.key" class="cmp-row">
              <div class="cmp-label">{{ row.label }}</div>
              <div class="cmp-values">
                <span class="money">{{ fmtMoney(row.d.current, cur) }}</span>
                <span class="muted small">上期 {{ fmtMoney(row.d.previous, cur) }}</span>
              </div>
              <div class="cmp-delta" :class="row.dirClass">
                <el-icon v-if="row.direction === 'up'"><Top /></el-icon>
                <el-icon v-else-if="row.direction === 'down'"><Bottom /></el-icon>
                <el-icon v-else><Minus /></el-icon>
                <span>{{ row.deltaText }}</span>
              </div>
            </div>
            <div v-if="comparison.category_deltas?.length" class="mt-12">
              <div class="muted small mb-6">分类变化（净支出，按变化额排序）</div>
              <div class="flex wrap" style="gap: 6px">
                <span v-for="c in comparison.category_deltas.slice(0, 6)" :key="c.category_id ?? 'none'" class="chip">
                  {{ c.category_name }} {{ Number(c.delta) >= 0 ? '+' : '' }}{{ fmtMoney(c.delta, cur) }}
                  <template v-if="c.delta_percent !== null">（{{ c.delta_percent > 0 ? '+' : '' }}{{ c.delta_percent }}%）</template>
                </span>
              </div>
            </div>
          </template>
        </div>
      </div>

      <!-- 成员统计 -->
      <div class="card mt-16" v-if="memberStats.length > 1 || ledgerStore.isShared">
        <div class="card-title">
          <span>成员消费统计</span>
          <span class="muted small">按记录人汇总（净支出 = 支出 − 退款）</span>
        </div>
        <el-table :data="memberStats" size="small">
          <el-table-column prop="username" label="成员" min-width="100" />
          <el-table-column label="角色" width="90">
            <template #default="{ row }">{{ roleLabel(row.role) }}</template>
          </el-table-column>
          <el-table-column label="收入" align="right">
            <template #default="{ row }"><span class="money text-income">{{ fmtMoney(row.income, cur) }}</span></template>
          </el-table-column>
          <el-table-column label="支出" align="right">
            <template #default="{ row }">{{ fmtMoney(row.expense, cur) }}</template>
          </el-table-column>
          <el-table-column label="退款" align="right">
            <template #default="{ row }">{{ fmtMoney(row.refund, cur) }}</template>
          </el-table-column>
          <el-table-column label="净支出" align="right">
            <template #default="{ row }"><span class="money">{{ fmtMoney(row.net_expense, cur) }}</span></template>
          </el-table-column>
          <el-table-column prop="count" label="笔数" align="right" width="70" />
        </el-table>
      </div>

      <div class="muted small mt-12">
        统计口径：基于未删除账单，按账本时区（{{ ledgerStore.current?.timezone }}）自然日归属。多币种换算使用最近生效的汇率快照（直接或反向），不跨币种三角换算。
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/http'
import EChart from '../components/EChart.vue'
import { useLedgerStore } from '../stores/ledger'
import { CURRENCY_CODES, addDays, dateStr, fmtMoney, roleLabel, todayStr } from '../utils/format'
import { showError } from '../utils/ui'

const router = useRouter()
const ledgerStore = useLedgerStore()
const currencies = CURRENCY_CODES

const preset = ref('month')
const range = ref<[string, string] | null>(null)
const currency = ref('')
const granularity = ref<'day' | 'week' | 'month'>('day')
const catType = ref<'expense' | 'income'>('expense')
const compareMode = ref('month')
const loading = ref(false)

const overview = ref<any>(null)
const trend = ref<any>(null)
const category = ref<any>(null)
const comparison = ref<any>(null)
const memberStats = ref<any[]>([])
const trendMissing = ref<any[]>([])

const cur = computed(() => currency.value || ledgerStore.current?.base_currency || 'CNY')

const allMissing = computed(() => {
  const map = new Map<string, any>()
  const collect = (list?: any[]) => {
    for (const m of list || []) map.set(`${m.base}->${m.quote}`, m)
  }
  collect(overview.value?.missing_rates)
  collect(trend.value?.missing_rates)
  collect(category.value?.missing_rates)
  collect(comparison.value?.missing_rates)
  return Array.from(map.values())
})

function presetRange(p: string): [string, string] {
  const now = new Date()
  if (p === 'last_month') {
    const first = new Date(now.getFullYear(), now.getMonth() - 1, 1)
    const last = new Date(now.getFullYear(), now.getMonth(), 0)
    return [dateStr(first), dateStr(last)]
  }
  if (p === 'last7') return [dateStr(addDays(now, -6)), todayStr()]
  if (p === 'last30') return [dateStr(addDays(now, -29)), todayStr()]
  if (p === 'year') return [`${now.getFullYear()}-01-01`, todayStr()]
  return [dateStr(new Date(now.getFullYear(), now.getMonth(), 1)), todayStr()]
}

function onPresetChange(v: any) {
  range.value = presetRange(String(v))
  // 对比模式跟随区间：本月/上月用月环比，近 7 天用周环比，今年用年同比，近 30 天用等长上期
  compareMode.value = ({ month: 'month', last_month: 'month', last7: 'week', year: 'year', last30: 'custom' } as any)[String(v)] || 'custom'
  loadAll()
}

function customApply() {
  if (!range.value || range.value.length !== 2) {
    showError({ message: '请选择开始和结束日期' })
    return
  }
  preset.value = ''
  compareMode.value = 'custom'
  loadAll()
}

function baseParams() {
  const [start, end] = range.value || presetRange('month')
  const p: any = { ledger_id: ledgerStore.currentId, start_date: start, end_date: end }
  if (currency.value) p.currency = currency.value
  return p
}

async function loadOverview() {
  overview.value = await api.get('/statistics/overview', baseParams())
}

async function loadTrend() {
  const p = { ...baseParams(), granularity: granularity.value }
  trend.value = await api.get('/statistics/trend', p)
}

async function loadCategory() {
  const p = { ...baseParams(), type: catType.value }
  category.value = await api.get('/statistics/category', p)
}

async function loadComparison() {
  const [start, end] = range.value || presetRange('month')
  const p: any = { ledger_id: ledgerStore.currentId }
  if (currency.value) p.currency = currency.value
  if (compareMode.value === 'custom') {
    p.period_type = 'custom'
    p.start_date = start
    p.end_date = end
  } else {
    p.period_type = compareMode.value
    p.end_date = end
  }
  comparison.value = await api.get('/statistics/comparison', p)
}

async function loadMembers() {
  if (!ledgerStore.isShared) {
    memberStats.value = []
    return
  }
  const data = await api.get('/statistics/members', baseParams())
  memberStats.value = data.items || []
}

async function loadAll() {
  if (!ledgerStore.currentId) return
  loading.value = true
  try {
    await Promise.all([loadOverview(), loadTrend(), loadCategory(), loadComparison(), loadMembers()])
  } catch (e) {
    showError(e)
  } finally {
    loading.value = false
  }
}

function onLedgerChange() {
  range.value = presetRange(preset.value || 'month')
  loadAll()
}

watch(
  () => ledgerStore.currentId,
  () => onLedgerChange(),
)

watch(
  () => ledgerStore.current?.base_currency,
  () => onLedgerChange(),
)

onMounted(() => {
  range.value = presetRange(preset.value)
  loadAll()
})

// ---------- 图表配置 ----------
const trendOption = computed(() => {
  const pts = trend.value?.points || []
  const labels = pts.map((p: any) => p.label)
  return {
    grid: { left: 10, right: 16, top: 36, bottom: 6, containLabel: true },
    tooltip: { trigger: 'axis', valueFormatter: (v: any) => `${cur.value} ${Number(v).toFixed(2)}` },
    legend: { top: 0, right: 0, itemWidth: 14, itemHeight: 8, textStyle: { color: '#8b806a', fontSize: 12 } },
    xAxis: {
      type: 'category',
      data: labels,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#eadfc8' } },
      axisLabel: { color: '#8b806a', fontSize: 11, interval: 'auto' },
    },
    yAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: '#f3ead8', type: 'dashed' } },
      axisLabel: { color: '#8b806a', fontSize: 11 },
    },
    series: [
      { name: '收入', type: 'line', data: pts.map((p: any) => Number(p.income)), smooth: true, symbolSize: 5, lineStyle: { color: '#1fa97a', width: 2 }, itemStyle: { color: '#1fa97a' } },
      { name: '支出', type: 'bar', data: pts.map((p: any) => Number(p.expense)), barMaxWidth: 14, itemStyle: { color: '#f6c945', borderRadius: [4, 4, 0, 0] } },
      { name: '退款', type: 'bar', data: pts.map((p: any) => Number(p.refund)), barMaxWidth: 14, itemStyle: { color: '#f08c2e', borderRadius: [4, 4, 0, 0] } },
      { name: '净支出', type: 'line', data: pts.map((p: any) => Number(p.net_expense)), smooth: true, symbolSize: 4, lineStyle: { color: '#b07e00', width: 2, type: 'dashed' }, itemStyle: { color: '#b07e00' } },
    ],
  }
})

const categoryOption = computed(() => {
  const items = (category.value?.items || []).filter((i: any) => Number(i.amount) > 0)
  return {
    tooltip: {
      trigger: 'item',
      formatter: (p: any) => `${p.name}<br/>${cur.value} ${Number(p.value).toFixed(2)}（${p.percent}%）`,
    },
    legend: { bottom: 0, type: 'scroll', textStyle: { color: '#6f6450', fontSize: 11 }, itemWidth: 10, itemHeight: 10 },
    series: [
      {
        type: 'pie',
        radius: ['46%', '70%'],
        center: ['50%', '44%'],
        padAngle: 2,
        itemStyle: { borderRadius: 5 },
        label: { show: false },
        data: items.map((i: any) => ({ name: i.category_name, value: Number(i.amount), itemStyle: { color: i.color } })),
      },
    ],
  }
})

const compareRows = computed(() => {
  const d = comparison.value?.deltas
  if (!d) return []
  const defs = [
    { key: 'net_expense', label: '净支出', invert: true },
    { key: 'expense', label: '支出', invert: true },
    { key: 'refund', label: '退款', invert: false },
    { key: 'income', label: '收入', invert: false },
    { key: 'balance', label: '结余', invert: false },
  ]
  return defs.map((def) => {
    const item = d[def.key]
    const delta = Number(item.delta)
    const pct = item.delta_percent
    const sign = delta > 0 ? '+' : ''
    const deltaText = `${sign}${fmtMoney(item.delta, cur.value)}${pct !== null ? `（${pct > 0 ? '+' : ''}${pct}%）` : '（上期为 0）'}`
    let dirClass = 'delta-flat'
    if (delta > 0) dirClass = def.invert ? 'delta-bad' : 'delta-good'
    else if (delta < 0) dirClass = def.invert ? 'delta-good' : 'delta-bad'
    return { ...def, d: item, direction: item.direction, deltaText, dirClass }
  })
})
</script>

<style scoped>
.stats-grid {
  display: grid;
  grid-template-columns: 1.15fr 1fr;
  gap: 16px;
}

.cat-wrap {
  display: grid;
  grid-template-columns: 220px 1fr;
  gap: 8px;
  align-items: center;
}

.cat-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-height: 250px;
  overflow-y: auto;
}

.cat-row {
  display: grid;
  grid-template-columns: 1.2fr auto 1fr auto;
  gap: 8px;
  align-items: center;
  font-size: 13px;
  padding: 4px 2px;
  border-bottom: 1px dashed var(--yl-line);
}

.cat-name {
  display: flex;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.share {
  min-width: 52px;
  text-align: right;
  color: #8a6400;
  font-weight: 600;
}

.cmp-row {
  display: grid;
  grid-template-columns: 64px 1.4fr 1.2fr;
  gap: 8px;
  align-items: center;
  padding: 9px 0;
  border-bottom: 1px dashed var(--yl-line);
}

.cmp-row:last-of-type {
  border-bottom: none;
}

.cmp-label {
  font-weight: 600;
  font-size: 13px;
}

.cmp-values {
  display: flex;
  flex-direction: column;
  line-height: 1.3;
}

.cmp-delta {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 3px;
  font-size: 12px;
  font-weight: 600;
  text-align: right;
  flex-wrap: wrap;
}

.delta-good {
  color: #12805c;
}

.delta-bad {
  color: #b3261e;
}

.delta-flat {
  color: var(--yl-muted);
}

@media (max-width: 1024px) {
  .stats-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 768px) {
  .cat-wrap {
    grid-template-columns: 1fr;
  }

  .cmp-row {
    grid-template-columns: 56px 1fr;
  }

  .cmp-delta {
    grid-column: span 2;
    justify-content: flex-start;
    padding-left: 64px;
  }
}
</style>
