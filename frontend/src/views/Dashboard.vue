<template>
  <div class="page dashboard-page">
    <div class="page-head dashboard-head">
      <div>
        <p class="eyebrow">{{ ledgerStore.isShared ? '共享账本' : '个人账本' }}<template v-if="ledgerStore.current?.member_count"> · {{ ledgerStore.current.member_count }} 名成员</template></p>
        <h2 class="page-title">你好，{{ auth.user?.username }}</h2>
        <div class="page-sub">
          {{ ledgerStore.current ? `${ledgerStore.current.name} · ${roleLabel(ledgerStore.myRole)} · ${ledgerStore.current.base_currency}` : '还没有可用账本' }}
        </div>
      </div>
      <el-radio-group v-model="preset" size="small" @change="loadAll">
        <el-radio-button value="month">本月</el-radio-button>
        <el-radio-button value="last_month">上月</el-radio-button>
        <el-radio-button value="last30">近 30 天</el-radio-button>
        <el-radio-button value="year">本年</el-radio-button>
      </el-radio-group>
    </div>

    <div v-if="loadingOverview && !hasLoaded && ledgerStore.current" class="dashboard-skeleton" aria-label="首页加载中">
      <el-skeleton animated>
        <template #template>
          <div class="skeleton-grid">
            <el-skeleton-item variant="rect" class="skeleton-hero" />
            <el-skeleton-item variant="rect" class="skeleton-side" />
            <el-skeleton-item variant="rect" class="skeleton-strip" />
            <el-skeleton-item variant="rect" class="skeleton-list" />
            <el-skeleton-item variant="rect" class="skeleton-chart" />
          </div>
        </template>
      </el-skeleton>
    </div>

    <div v-else-if="!ledgerStore.current && ledgerStore.loaded" class="card">
      <el-empty description="还没有账本，去创建或加入一个吧">
        <el-button type="primary" @click="router.push('/ledgers')">前往账本管理</el-button>
      </el-empty>
    </div>

    <template v-else-if="ledgerStore.current">
      <section class="top-grid">
        <div class="overview-column">
          <article class="hero-card">
            <div class="hero-copy">
              <span class="hero-label">{{ presetLabel }}净支出</span>
              <strong class="hero-value">{{ fmtMoney(overview?.net_expense, cur) }}</strong>
              <span class="hero-sub">支出减退款 · 共 {{ overview?.transaction_count ?? 0 }} 笔 · 日均 {{ fmtMoney(overview?.avg_daily_net_expense, cur) }}</span>
            </div>
            <div class="hero-range">
              <span>统计区间</span>
              <strong>{{ overview?.start_date || '—' }}<br />至 {{ overview?.end_date || '—' }}</strong>
            </div>
          </article>

          <div class="metric-row">
            <div class="metric metric-income">
              <div class="label">收入</div>
              <div class="value amount-income">{{ fmtMoney(overview?.income, cur) }}</div>
              <div class="sub">{{ presetLabel }}累计</div>
            </div>
            <div class="metric metric-expense">
              <div class="label">支出 / 退款</div>
              <div class="value">{{ fmtMoney(overview?.expense, cur) }}</div>
              <div class="sub">退款 {{ fmtMoney(overview?.refund, cur) }}</div>
            </div>
            <div class="metric metric-balance">
              <div class="label">结余</div>
              <div class="value" :class="Number(overview?.balance || 0) >= 0 ? 'amount-income' : 'amount-expense'">{{ fmtMoney(overview?.balance, cur) }}</div>
              <div class="sub">收入 − 净支出</div>
            </div>
          </div>
        </div>

        <article class="card budget-card">
          <div class="card-title">
            <span>预算进度</span>
            <el-button link type="primary" size="small" @click="router.push('/budgets')">{{ ledgerStore.perm.can_manage_budget ? '管理预算' : '查看预算' }}</el-button>
          </div>
          <div v-if="loadingOverview && !budgetItems.length" class="budget-loading"><el-skeleton :rows="4" animated /></div>
          <div v-else-if="!budgetItems.length" class="empty-tip budget-empty">
            <strong>暂无生效中的预算</strong>
            <span>设一个周期预算，首页就能直接看到还剩多少。</span>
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
              <div class="budget-period">{{ budgetPeriodLabel(b.period_type) }}预算 · {{ b.period_start }} 至 {{ b.period_end }}</div>
              <el-progress :percentage="Math.min(100, Number(b.usage_percent))" :stroke-width="8" :show-text="false" :color="progressColor(b.status)" class="mt-8" />
              <div class="flex between mt-8 small">
                <span class="muted">已用 {{ fmtMoney(b.spent, b.currency) }} / {{ fmtMoney(b.amount, b.currency) }}</span>
                <span :class="Number(b.remaining) < 0 ? 'amount-expense' : 'budget-remaining'">
                  {{ Number(b.remaining) < 0 ? `超支 ${fmtMoney(Math.abs(Number(b.remaining)), b.currency)}` : `剩余 ${fmtMoney(b.remaining, b.currency)}` }}
                </span>
              </div>
            </div>
          </div>
        </article>
      </section>

      <el-alert
        v-if="overview?.missing_rates?.length"
        class="mt-12"
        type="warning"
        :closable="false"
        show-icon
        :title="`部分币种缺少汇率，未计入以上合计：${overview.missing_rates.map((m: any) => `${m.base}→${m.quote}`).join('、')}。可在管理后台维护汇率。`"
      />

      <section class="smart-strip mt-16">
        <div class="smart-copy">
          <span class="smart-kicker"><el-icon><MagicStick /></el-icon>一句话记多笔</span>
          <strong>“中午吃饭 14，晚上吃饭 13”</strong>
          <span>说完生成草稿，确认后才写入账本。</span>
        </div>
        <div class="smart-actions">
          <el-button v-if="ledgerStore.perm.can_add_transaction" type="primary" size="large" @click="router.push('/smart-entry')">开始智能记账</el-button>
          <el-button v-else type="primary" size="large" @click="router.push('/transactions')">查看账单</el-button>
          <button v-if="ledgerStore.perm.can_add_transaction" class="strip-link" type="button" @click="router.push({ path: '/transactions', query: { new: '1' } })">手动记一笔</button>
          <button class="strip-link ai-link" type="button" @click="router.push('/assistant')">问 AI 助手</button>
        </div>
      </section>

      <section class="bottom-grid mt-16">
        <article class="card recent-card">
          <div class="card-title">
            <span>最近账单</span>
            <el-button link type="primary" size="small" @click="router.push('/transactions')">全部账单</el-button>
          </div>
          <div v-if="loadingOverview && !recent.length" class="recent-loading"><el-skeleton :rows="5" animated /></div>
          <div v-else-if="!recent.length" class="empty-tip">
            还没有账单，试试用一句话记第一笔：
            <span class="link" @click="router.push('/smart-entry')">「早餐5元，午餐20元」</span>
          </div>
          <div v-else class="recent-list">
            <button v-for="t in recent" :key="t.id" class="recent-row" type="button" @click="router.push(`/transactions/${t.id}`)">
              <span class="cat-dot" :style="{ background: t.category_color }">
                <el-icon :size="15" color="#fff"><component :is="resolveIcon(t.category_icon)" /></el-icon>
              </span>
              <span class="grow recent-main">
                <span class="r-title">{{ t.note || t.category_name }}</span>
                <span class="muted small">{{ t.transaction_date }} · {{ t.category_name }}</span>
              </span>
              <span class="creator" :title="`记录人：${t.creator_name || '未知'}`">
                <i>{{ creatorInitial(t.creator_name) }}</i><span>{{ t.creator_name }}</span>
              </span>
              <span class="money r-amount" :class="'text-' + t.type">
                {{ t.type === 'expense' ? '-' : '+' }}{{ fmtMoney(t.amount, t.currency) }}
              </span>
            </button>
          </div>
        </article>

        <div class="insight-column">
          <article class="card trend-card">
            <div class="card-title">
              <span>近 14 天收支趋势</span>
              <el-button link type="primary" size="small" @click="router.push('/statistics')">查看统计</el-button>
            </div>
            <e-chart :option="trendOption" height="218px" />
          </article>

          <article class="card category-card">
            <div class="card-title">
              <span>{{ presetLabel }}支出分类</span>
              <el-button link type="primary" size="small" @click="router.push('/statistics')">分类详情</el-button>
            </div>
            <div v-if="loadingOverview && !categoryItems.length" class="category-loading"><el-skeleton :rows="3" animated /></div>
            <div v-else-if="!categoryItems.length" class="empty-tip category-empty">该区间暂无支出分类数据</div>
            <div v-else class="category-list">
              <div v-for="item in categoryItems.slice(0, 5)" :key="item.category_id ?? 'none'" class="category-row">
                <span class="category-name"><i :style="{ background: item.color }"></i>{{ item.category_name }}</span>
                <span class="category-bar"><i :style="{ width: `${Math.min(100, Number(item.share_percent || 0))}%`, background: item.color }"></i></span>
                <span class="category-meta">{{ item.count }} 笔 · {{ item.share_percent }}%</span>
                <strong class="money">{{ fmtMoney(item.amount, cur) }}</strong>
              </div>
            </div>
          </article>
        </div>
      </section>

      <button v-if="ledgerStore.perm.can_add_transaction" class="fab hide-mobile" type="button" aria-label="智能记账" title="智能记账" @click="router.push('/smart-entry')">
        <el-icon :size="22"><Plus /></el-icon>
      </button>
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
import { addDays, budgetPeriodLabel, budgetStatusClass, budgetStatusLabel, dateStr, fmtMoney, roleLabel, todayStr } from '../utils/format'
import { resolveIcon } from '../utils/icons'

const router = useRouter()
const auth = useAuthStore()
const ledgerStore = useLedgerStore()

const preset = ref<'month' | 'last_month' | 'last30' | 'year'>('month')
const loadingOverview = ref(true)
const hasLoaded = ref(false)
const overview = ref<any>(null)
const budgetItems = ref<any[]>([])
const recent = ref<any[]>([])
const trendPoints = ref<any[]>([])
const categoryItems = ref<any[]>([])

const cur = computed(() => overview.value?.currency || ledgerStore.current?.base_currency || 'CNY')
const presetLabel = computed(() => ({ month: '本月', last_month: '上月', last30: '近 30 天', year: '本年' }[preset.value]))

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
  if (presetVal === 'year') {
    return { start: `${now.getFullYear()}-01-01`, end: todayStr() }
  }
  const first = new Date(now.getFullYear(), now.getMonth(), 1)
  return { start: dateStr(first), end: todayStr() }
}

function creatorInitial(name?: string): string { return (name || '?').slice(0, 1).toUpperCase() }

function progressColor(status: string): string {
  return ({ normal: '#4f7d5a', yellow: '#eda921', orange: '#c96f2e', exceeded: '#b84a3a' } as any)[status] || '#4f7d5a'
}

const trendOption = computed(() => {
  const labels = trendPoints.value.map((p: any) => p.label)
  const expenses = trendPoints.value.map((p: any) => Number(p.net_expense))
  const incomes = trendPoints.value.map((p: any) => Number(p.income))
  return {
    grid: { left: 8, right: 12, top: 30, bottom: 4, containLabel: true },
    tooltip: { trigger: 'axis', valueFormatter: (v: any) => `${cur.value} ${Number(v).toFixed(2)}` },
    legend: { top: 0, right: 0, itemWidth: 12, itemHeight: 8, textStyle: { color: '#776653', fontSize: 12 } },
    xAxis: {
      type: 'category',
      data: labels,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: '#d8c6a4' } },
      axisLabel: { color: '#776653', fontSize: 11 },
    },
    yAxis: {
      type: 'value',
      splitLine: { lineStyle: { color: '#eadfc9', type: 'dashed' } },
      axisLabel: { color: '#776653', fontSize: 11 },
    },
    series: [
      {
        name: '净支出',
        type: 'bar',
        data: expenses,
        barMaxWidth: 16,
        itemStyle: { color: '#eda921', borderRadius: [5, 5, 0, 0] },
      },
      {
        name: '收入',
        type: 'line',
        data: incomes,
        smooth: true,
        symbolSize: 6,
        lineStyle: { color: '#4f7d5a', width: 2 },
        itemStyle: { color: '#4f7d5a' },
      },
    ],
  }
})

async function loadAll() {
  const lid = ledgerStore.currentId
  if (!lid) {
    loadingOverview.value = false
    return
  }
  const { start, end } = rangeOf(preset.value)
  loadingOverview.value = true
  try {
    const results = await Promise.allSettled([
      api.get('/statistics/overview', { ledger_id: lid, start_date: start, end_date: end }),
      api.get('/budgets/overview', { ledger_id: lid }),
      api.get('/transactions', { ledger_id: lid, page_size: 6 }),
      api.get('/statistics/trend', {
        ledger_id: lid,
        granularity: 'day',
        start_date: dateStr(addDays(new Date(), -13)),
        end_date: todayStr(),
      }),
      api.get('/statistics/category', { ledger_id: lid, start_date: start, end_date: end, type: 'expense' }),
    ])
    const [ov, budgetData, txData, trendData, categoryData] = results
    if (ov.status === 'fulfilled') overview.value = ov.value
    if (budgetData.status === 'fulfilled') budgetItems.value = budgetData.value.items || []
    if (txData.status === 'fulfilled') recent.value = txData.value.items || []
    if (trendData.status === 'fulfilled') trendPoints.value = trendData.value.points || []
    if (categoryData.status === 'fulfilled') categoryItems.value = categoryData.value.items || []
    if (results.some((r) => r.status === 'fulfilled')) hasLoaded.value = true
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
.dashboard-page { position: relative; }
.dashboard-head { align-items: flex-end; }
.eyebrow { margin: 0 0 5px; color: #8f5d00; font-size: 12px; font-weight: 750; letter-spacing: .08em; }
.skeleton-grid { display: grid; grid-template-columns: 1.45fr .85fr; gap: 16px; }
.skeleton-hero { height: 238px; border-radius: 16px; } .skeleton-side { height: 238px; border-radius: 16px; }
.skeleton-strip { grid-column: 1 / -1; height: 92px; border-radius: 16px; }
.skeleton-list, .skeleton-chart { height: 330px; border-radius: 16px; }
.top-grid { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(320px, .82fr); gap: 16px; align-items: stretch; }
.overview-column { display: grid; gap: 14px; min-width: 0; }
.hero-card { position: relative; overflow: hidden; display: flex; justify-content: space-between; gap: 24px; min-height: 158px; padding: 24px 26px; border: 1px solid #e3c476; border-radius: 16px; background: #fff6d9; box-shadow: var(--yl-shadow); }
.hero-card::after { content: '账'; position: absolute; right: 92px; bottom: -42px; color: rgba(183,119,0,.09); font-family: var(--yl-serif); font-size: 132px; font-weight: 900; line-height: 1; pointer-events: none; }
.hero-copy { position: relative; z-index: 1; display: flex; flex-direction: column; justify-content: center; min-width: 0; }
.hero-label { color: #7a5200; font-size: 13px; font-weight: 750; letter-spacing: .06em; }
.hero-value { margin: 5px 0 7px; color: var(--yl-brown); font-family: var(--yl-number); font-size: clamp(38px, 4vw, 54px); line-height: 1.08; font-weight: 800; font-variant-numeric: tabular-nums; }
.hero-sub { color: #776653; font-size: 13px; }
.hero-range { position: relative; z-index: 1; align-self: center; flex-shrink: 0; padding-left: 20px; border-left: 1px dashed #d8bd7d; color: #776653; font-size: 12px; line-height: 1.65; }
.hero-range strong { display: block; margin-top: 3px; color: var(--yl-ink-soft); font-size: 13px; }
.metric-row { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.metric-income::before { background: var(--yl-green); } .metric-expense::before { background: var(--yl-red); } .metric-balance::before { background: var(--yl-blue); }
.budget-card { min-height: 100%; }
.budget-empty { display: flex; flex-direction: column; align-items: center; gap: 6px; padding-top: 34px; }
.budget-empty strong { color: var(--yl-ink-soft); } .budget-empty span { font-size: 13px; }
.budget-list { display: flex; flex-direction: column; gap: 17px; }
.b-name { font-size: 13px; font-weight: 700; }
.budget-period { margin-top: 3px; color: var(--yl-muted); font-size: 12px; }
.budget-remaining { color: var(--yl-green); font-weight: 650; }
.b-status { padding: 1px 8px; border-radius: 999px; font-size: 12px; font-weight: 700; }
.b-status.budget-normal { background: var(--yl-green-soft); color: #385f42; }
.b-status.budget-yellow { background: #fff0c2; color: #7a5200; }
.b-status.budget-orange { background: #fbe9d7; color: #8a4a16; }
.b-status.budget-exceeded { background: var(--yl-red-soft); color: #8f3327; }
.smart-strip { display: flex; align-items: center; justify-content: space-between; gap: 24px; padding: 18px 20px; border-radius: 16px; background: var(--yl-brown); color: #f7ecd4; box-shadow: var(--yl-shadow); }
.smart-copy { display: flex; align-items: baseline; gap: 14px; flex-wrap: wrap; min-width: 0; }
.smart-kicker { display: inline-flex; align-items: center; gap: 6px; color: #ffd66e; font-size: 13px; font-weight: 750; }
.smart-copy strong { color: #fff8e6; font-family: var(--yl-serif); font-size: 19px; }
.smart-copy > span:last-child { color: #d9c8a8; font-size: 13px; }
.smart-actions { display: flex; align-items: center; gap: 8px; flex-shrink: 0; }
.strip-link { padding: 9px 11px; border: 1px solid rgba(247,236,212,.28); border-radius: 10px; background: transparent; color: #f7ecd4; cursor: pointer; font-weight: 650; }
.strip-link:hover { background: rgba(255,248,230,.09); }
.ai-link { color: #c9d9e8; }
.bottom-grid { display: grid; grid-template-columns: minmax(0, 1.18fr) minmax(360px, .92fr); gap: 16px; align-items: start; }
.insight-column { display: grid; gap: 16px; min-width: 0; }
.recent-list { display: flex; flex-direction: column; }
.recent-row { width: 100%; display: flex; align-items: center; gap: 12px; padding: 12px 6px; border: 0; border-bottom: 1px dashed var(--yl-line); background: transparent; color: inherit; cursor: pointer; text-align: left; }
.recent-row:last-child { border-bottom: 0; } .recent-row:hover { border-radius: 10px; background: #fff8e8; }
.cat-dot { width: 34px; height: 34px; display: inline-flex; flex-shrink: 0; align-items: center; justify-content: center; border-radius: 10px; }
.recent-main { display: flex; flex-direction: column; min-width: 0; }
.r-title { overflow: hidden; font-size: 14px; font-weight: 650; text-overflow: ellipsis; white-space: nowrap; }
.creator { display: inline-flex; align-items: center; gap: 6px; flex-shrink: 0; color: var(--yl-muted); font-size: 12px; }
.creator i { width: 24px; height: 24px; display: inline-flex; align-items: center; justify-content: center; border-radius: 50%; background: #f3e5c3; color: #7a5200; font-size: 11px; font-style: normal; font-weight: 800; }
.r-amount { min-width: 92px; font-size: 15px; text-align: right; }
.category-list { display: flex; flex-direction: column; gap: 12px; }
.category-row { display: grid; grid-template-columns: 76px minmax(70px, 1fr) 82px 92px; align-items: center; gap: 10px; font-size: 12px; }
.category-name { display: inline-flex; align-items: center; gap: 6px; overflow: hidden; color: var(--yl-ink-soft); font-weight: 700; text-overflow: ellipsis; white-space: nowrap; }
.category-name i { width: 8px; height: 8px; flex-shrink: 0; border-radius: 50%; }
.category-bar { height: 7px; overflow: hidden; border-radius: 999px; background: #f0e4cc; }
.category-bar i { display: block; height: 100%; min-width: 3px; border-radius: inherit; }
.category-meta { color: var(--yl-muted); text-align: right; white-space: nowrap; }
.category-row strong { text-align: right; }
.category-empty { padding: 18px 8px; }
.fab { position: fixed; right: 34px; bottom: 32px; z-index: 30; width: 54px; height: 54px; display: inline-flex; align-items: center; justify-content: center; border: 1px solid #c98200; border-radius: 50%; background: var(--yl-yellow); color: var(--yl-brown); cursor: pointer; box-shadow: 0 10px 24px rgba(140,90,0,.24); }
.fab:hover { background: #f4b83c; transform: translateY(-1px); }
@media (max-width: 1120px) {
  .top-grid, .bottom-grid { grid-template-columns: 1fr; }
  .budget-card { min-height: auto; }
}
@media (max-width: 768px) {
  .dashboard-head { align-items: flex-start; }
  .skeleton-grid { grid-template-columns: 1fr; } .skeleton-strip { grid-column: auto; }
  .hero-card { min-height: 142px; padding: 20px; } .hero-range { display: none; } .hero-card::after { right: 8px; }
  .metric-row { grid-template-columns: 1fr; gap: 10px; }
  .smart-strip { align-items: flex-start; flex-direction: column; gap: 14px; padding: 17px; }
  .smart-copy { align-items: flex-start; flex-direction: column; gap: 5px; }
  .smart-actions { width: 100%; flex-wrap: wrap; } .smart-actions .el-button { flex: 1; }
  .creator span { display: none; } .r-amount { min-width: 78px; }
  .category-row { grid-template-columns: 64px minmax(48px, 1fr) 72px 82px; gap: 7px; }
}
</style>
