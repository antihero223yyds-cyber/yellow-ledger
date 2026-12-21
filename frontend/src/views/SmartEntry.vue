<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">智能记账</h2>
        <div class="page-sub">用自然语言描述收支，系统自动识别并生成待确认草稿，确认后才会真正写入账本。</div>
      </div>
    </div>

    <div v-if="!ledgerStore.current" class="card">
      <el-empty description="请先创建或加入账本"><el-button type="primary" @click="router.push('/ledgers')">账本管理</el-button></el-empty>
    </div>

    <template v-else>
      <div class="card">
        <el-alert v-if="meta && meta.ai_enabled === false" type="error" :closable="false" show-icon class="mb-12" title="平台管理员已暂时关闭 AI 功能，请联系管理员或稍后再试。" />
        <el-input
          v-model="text"
          type="textarea"
          :rows="3"
          maxlength="1000"
          show-word-limit
          resize="none"
          placeholder="例如：早餐5元，午餐20元，打车15元；或 昨天买书花了45元"
          @keydown="onKeydown"
        />
        <div class="flex between wrap mt-12">
          <div class="flex wrap examples">
            <span class="muted small">试试：</span>
            <span v-for="ex in examples" :key="ex" class="chip example-chip" @click="text = ex">{{ ex }}</span>
          </div>
          <el-button type="primary" :loading="parsing" :disabled="!text.trim()" @click="parse">
            <el-icon><MagicStick /></el-icon>
            <span>解析为草稿</span>
          </el-button>
        </div>
      </div>

      <!-- 解析结果草稿 -->
      <div v-if="draft" class="card mt-16 draft-card">
        <div class="flex between wrap">
          <div class="flex wrap">
            <strong class="draft-title">待确认草稿</strong>
            <el-tag size="small" :type="draft.parser_type === 'rule' ? 'info' : 'warning'" effect="plain">
              {{ parserLabel(draft.parser_type) }}
            </el-tag>
            <span class="muted small">草稿有效期剩余 {{ countdown || '—' }}</span>
          </div>
          <div class="flex">
            <el-button :disabled="confirming" @click="cancelDraft">取消草稿</el-button>
            <el-button type="primary" :loading="confirming" :disabled="!items.length" @click="confirm">
              <el-icon><CircleCheck /></el-icon>
              <span>确认入账{{ items.length ? `（${items.length} 笔）` : '' }}</span>
            </el-button>
          </div>
        </div>

        <div class="mt-12">
          <el-alert
            v-for="w in draftWarnings"
            :key="w.key"
            :type="w.type"
            :closable="false"
            show-icon
            :title="w.text"
            class="warn-item"
          />
        </div>

        <!-- 需要澄清（如纠正语句无法唯一定位） -->
        <div v-if="draft.requires_action && draft.clarification" class="clarify-box mt-12">
          <div class="clarify-title"><el-icon><QuestionFilled /></el-icon> 需要你补充信息</div>
          <div class="clarify-msg">{{ draft.clarification.message }}</div>
          <div v-if="draft.clarification.candidates?.length" class="mt-8">
            <div class="muted small mb-6">相关账单参考（可复制其描述后重新描述要修改的账单）：</div>
            <div v-for="c in draft.clarification.candidates" :key="c.id" class="cand-row">
              <span class="chip">{{ c.transaction_date }}</span>
              <span class="grow">{{ c.note || c.category_name }}</span>
              <span class="money">{{ fmtMoney(c.amount, c.currency) }}</span>
            </div>
          </div>
          <div class="muted small mt-8">此草稿不会写入任何账单，请取消后重新输入更明确的描述。</div>
        </div>

        <!-- 可编辑条目 -->
        <div v-if="items.length" class="items-wrap mt-12">
          <div class="muted small mb-8">共 {{ items.length }} 条，你可以修改金额、类型、分类、日期、备注后再确认：</div>
          <div v-for="(it, idx) in items" :key="it._key" class="item-card">
            <div class="flex between wrap item-head">
              <div class="flex wrap">
                <span class="item-idx">{{ idx + 1 }}</span>
                <el-tag v-if="it.action === 'update'" type="warning" effect="dark" size="small">修改原账单</el-tag>
                <el-tag v-else :type="it.type === 'income' ? 'success' : it.type === 'refund' ? 'warning' : 'danger'" effect="light" size="small">
                  {{ it.type === 'income' ? '收入' : it.type === 'refund' ? '退款' : '支出' }}
                </el-tag>
                <el-tag v-for="w in it.warnings || []" :key="w" size="small" type="warning" effect="plain">{{ itemWarnLabel(w) }}</el-tag>
                <span v-if="it.source === 'llm'" class="chip">大模型解析</span>
              </div>
              <el-button text type="danger" size="small" :disabled="it.action === 'update' ? false : items.length <= 1" @click="removeItem(idx)">
                <el-icon><Delete /></el-icon>移除
              </el-button>
            </div>

            <div v-if="it.action === 'update' && it.target_before" class="update-before mt-8">
              原账单：{{ it.target_before.transaction_date }} · {{ it.target_before.note || it.target_before.category_name }} ·
              {{ fmtMoney(it.target_before.amount, it.target_before.currency) }}（{{ typeLabel(it.target_before.type) }}）
            </div>

            <el-form label-position="top" class="item-form mt-8">
              <div class="form-grid">
                <el-form-item label="类型" class="fi-type">
                  <el-radio-group v-model="it.type" size="small" @change="onTypeChange(it)">
                    <el-radio-button value="expense">支出</el-radio-button>
                    <el-radio-button value="income">收入</el-radio-button>
                    <el-radio-button value="refund">退款</el-radio-button>
                  </el-radio-group>
                </el-form-item>
                <el-form-item label="金额" class="fi-amount">
                  <el-input-number
                    v-model="it.amount"
                    :min="0"
                    :precision="2"
                    :step="1"
                    :controls="false"
                    placeholder="请输入金额"
                    class="w-full amount-input"
                  />
                </el-form-item>
                <el-form-item label="币种" class="fi-currency">
                  <el-select v-model="it.currency" placeholder="币种">
                    <el-option v-for="c in currencies" :key="c" :label="c" :value="c" />
                  </el-select>
                </el-form-item>
                <el-form-item label="日期" class="fi-date">
                  <el-date-picker v-model="it.transaction_at" type="date" value-format="YYYY-MM-DD" format="YYYY-MM-DD" :clearable="false" class="w-full" />
                </el-form-item>
                <el-form-item label="分类" class="fi-category">
                  <el-select v-model="it.category_id" clearable placeholder="未分类" class="w-full">
                    <el-option v-for="c in catOptions(it.type)" :key="c.id" :label="c.name" :value="c.id">
                      <span class="flex">
                        <span class="dot" :style="{ background: c.color }"></span>{{ c.name }}
                      </span>
                    </el-option>
                  </el-select>
                </el-form-item>
                <el-form-item label="备注" class="fi-note">
                  <el-input v-model="it.note" maxlength="255" placeholder="用途/备注" />
                </el-form-item>
              </div>
              <el-form-item v-if="it.type === 'refund'" label="关联的原支出（退款必选）" class="mb-0">
                <el-select v-model="it.refund_of_id" filterable clearable placeholder="选择被退款的原支出账单" class="w-full">
                  <el-option v-for="o in refundOptions(it)" :key="o.id" :label="o.label" :value="o.id">
                    <span class="refund-opt">{{ o.label }}</span>
                  </el-option>
                </el-select>
                <div v-if="it.refund_candidates?.length" class="muted small mt-6">系统根据描述推荐了 {{ it.refund_candidates.length }} 个候选原账单，已列在选项顶部。</div>
              </el-form-item>
            </el-form>
          </div>
        </div>

        <!-- 合计预览 -->
        <div v-if="totals.length" class="totals-box mt-12">
          <div class="muted small mb-6">草稿合计（仅按币种分别预览，入账时由后端重新校验计算；缺少金额的条目不参与合计）：</div>
          <div class="flex wrap">
            <span v-for="t in totals" :key="t.currency" class="chip total-chip">
              {{ t.currency }}：支出 {{ t.expense.toFixed(2) }} · 收入 {{ t.income.toFixed(2) }} · 退款 {{ t.refund.toFixed(2) }}（{{ t.count }} 笔）
            </span>
          </div>
        </div>
      </div>

      <!-- 入账成功结果 -->
      <div v-if="result" class="card mt-16">
        <div class="flex between wrap">
          <div class="flex">
            <el-icon color="#1fa97a" :size="22"><CircleCheckFilled /></el-icon>
            <strong>入账成功！{{ result.result.count }} 笔账单已写入「{{ ledgerStore.current.name }}」</strong>
          </div>
          <div class="flex">
            <el-button size="small" @click="result = null">继续记账</el-button>
            <el-button size="small" type="primary" @click="router.push('/transactions')">查看账单</el-button>
          </div>
        </div>
        <div class="mt-12">
          <div v-for="t in result.result.items" :key="t.id" class="recent-row" @click="router.push(`/transactions/${t.id}`)">
            <span class="chip">{{ typeLabel(t.type) }}</span>
            <span class="grow">{{ t.note || t.category_name }} <span class="muted small">· {{ t.transaction_date }} · {{ t.category_name }}</span></span>
            <span class="money" :class="'text-' + t.type">{{ fmtMoney(t.amount, t.currency) }}</span>
          </div>
        </div>
      </div>

      <div class="muted small mt-12 tips">
        温馨提示：AI 只负责理解文本；金额加减、退款余额、分类与币种校验由后端完成；解析结果必须先经你确认才写入。退款不能超过原支出可退款余额。
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/http'
import { useLedgerStore } from '../stores/ledger'
import { fmtMoney, typeLabel } from '../utils/format'
import { showError, showSuccess, showWarn } from '../utils/ui'

const router = useRouter()
const ledgerStore = useLedgerStore()

const examples = [
  '早餐5元，午餐20元，晚餐30元',
  '工资到账5000元，吃饭30元，打车20元',
  '昨天打车25元',
  '咖啡花了5新币，买书花了30人民币',
  '吃饭花了二十多块',
  '把今天午餐从25元改成20元',
  '退货退回200元，关联昨天的衣服消费',
]

const WARNING_TEXT: Record<string, { text: string; type: 'warning' | 'info' | 'error' }> = {
  missing_amount: { text: '有账单缺少金额，已用空值标出，请补全后再确认（系统不会自动猜测金额）。', type: 'warning' },
  fuzzy_amount: { text: '检测到模糊金额（如“二十多”“大概”），已按约数填写，请确认具体金额。', type: 'warning' },
  refund_needs_original: { text: '退款必须关联原支出账单。系统未能唯一确定原账单，请在退款条目中选择对应的原支出。', type: 'warning' },
  correction: { text: '已识别为纠正语句：确认后将修改原账单金额，不会新建账单。', type: 'info' },
  llm_used: { text: '本地规则未能完整解析，已调用大模型补全；结果仍需你逐项核对后确认。', type: 'warning' },
  llm_failed: { text: '大模型服务暂时不可用，已降级为本地规则解析结果，请手动补全缺失信息。', type: 'warning' },
  llm_empty: { text: '大模型没有返回可用的账单结果，请补充金额或用途后重新解析。', type: 'warning' },
  llm_not_configured: { text: '未配置大模型服务，当前仅使用本地规则解析；复杂语句可能识别不全。', type: 'info' },
  llm_low_confidence: { text: '大模型对部分条目置信度较低，请重点核对这些条目。', type: 'warning' },
  correction_target_not_found: { text: '未能唯一定位要修改的账单，请补充日期、原金额或备注关键词后重试。', type: 'warning' },
}
const ITEM_WARN_LABEL: Record<string, string> = {
  missing_amount: '缺金额',
  fuzzy_amount: '模糊金额',
  refund_needs_original: '待选原支出',
  correction: '纠正',
  llm_low_confidence: '低置信度',
}

const text = ref('')
const parsing = ref(false)
const confirming = ref(false)
const draft = ref<any>(null)
const items = ref<any[]>([])
const result = ref<any>(null)
const meta = ref<any>(null)
const expenseCats = ref<any[]>([])
const incomeCats = ref<any[]>([])
const recentExpenses = ref<any[]>([])
const currencies = ref<string[]>(['CNY', 'USD', 'HKD', 'EUR', 'JPY', 'GBP', 'SGD', 'AUD', 'CAD', 'KRW', 'THB', 'MYR'])
const countdown = ref('')
let timer: any = null
let keySeed = 1

const draftWarnings = computed(() => {
  const list: { key: string; text: string; type: 'warning' | 'info' | 'error' }[] = []
  const seen = new Set<string>()
  for (const w of draft.value?.warnings || []) {
    if (seen.has(w)) continue
    seen.add(w)
    const conf = WARNING_TEXT[w]
    if (conf) list.push({ key: w, ...conf })
  }
  return list
})

const parserLabel = (p: string) => ({ rule: '本地规则解析', llm: '大模型解析', hybrid: '规则 + 大模型混合解析' } as any)[p] || p

const totals = computed(() => {
  const map: Record<string, any> = {}
  for (const it of items.value) {
    if (it.action !== 'create') continue
    if (it.amount === null || it.amount === undefined || it.amount === '') continue
    const key = it.currency || 'CNY'
    const g = map[key] || { currency: key, expense: 0, income: 0, refund: 0, count: 0 }
    g[it.type] += Number(it.amount || 0)
    g.count += 1
    map[key] = g
  }
  return Object.values(map)
})

function catOptions(type: string) {
  return type === 'income' ? incomeCats.value : expenseCats.value
}

function itemWarnLabel(w: string) {
  return ITEM_WARN_LABEL[w] || w
}

function toDateInput(iso: string): string {
  if (!iso) return ''
  if (iso.length === 10) return iso
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}`
}

function normalizeItem(src: any): any {
  const hasAmount = src.amount !== null && src.amount !== undefined && src.amount !== ''
  const dateVal = src.transaction_at || ''
  return {
    ...src,
    _key: keySeed++,
    amount: hasAmount ? Number(src.amount) : null,
    currency: src.currency || ledgerStore.current?.base_currency || 'CNY',
    category_id: src.category_id ?? null,
    transaction_at: toDateInput(dateVal),
    _orig_date: toDateInput(dateVal),
    _iso: dateVal,
    note: src.note || '',
    refund_of_id: src.refund_of_id ?? null,
    refund_candidates: src.refund_candidates || [],
    warnings: [...(src.warnings || [])],
  }
}

function refundOptions(it: any) {
  const map = new Map<number, any>()
  for (const c of it.refund_candidates || []) {
    map.set(c.id, {
      id: c.id,
      label: `推荐 · ${c.transaction_date} · ${c.note || c.category_name} · ${Number(c.amount).toFixed(2)} ${c.currency}`,
    })
  }
  for (const r of recentExpenses.value) {
    if (map.has(r.id)) continue
    map.set(r.id, {
      id: r.id,
      label: `${r.transaction_date} · ${r.note || r.category_name} · ${Number(r.amount).toFixed(2)} ${r.currency}`,
    })
  }
  return Array.from(map.values())
}

function onTypeChange(it: any) {
  if (it.type === 'income') {
    if (it.category_id && !incomeCats.value.some((c) => c.id === it.category_id)) it.category_id = null
    it.refund_of_id = null
  } else {
    if (it.category_id && !expenseCats.value.some((c) => c.id === it.category_id)) it.category_id = null
    if (it.type === 'expense') it.refund_of_id = null
  }
}

function removeItem(idx: number) {
  items.value.splice(idx, 1)
}

async function loadBase() {
  if (!ledgerStore.currentId) return
  try {
    const [exp, inc, metaData] = await Promise.all([
      api.get(`/ledgers/${ledgerStore.currentId}/categories`, { type: 'expense' }),
      api.get(`/ledgers/${ledgerStore.currentId}/categories`, { type: 'income' }),
      api.get('/meta'),
    ])
    expenseCats.value = exp
    incomeCats.value = inc
    meta.value = metaData
    if (metaData.supported_currencies?.length) currencies.value = metaData.supported_currencies
  } catch (e) {
    showError(e)
  }
}

async function loadRecentExpenses() {
  if (!ledgerStore.currentId) return
  try {
    const data = await api.get('/transactions', { ledger_id: ledgerStore.currentId, type: 'expense', page_size: 40 })
    recentExpenses.value = data.items || []
  } catch {
    recentExpenses.value = []
  }
}

function startCountdown() {
  clearInterval(timer)
  const tick = () => {
    if (!draft.value?.expires_at) {
      countdown.value = ''
      return
    }
    const left = Math.floor((new Date(draft.value.expires_at).getTime() - Date.now()) / 1000)
    if (left <= 0) {
      countdown.value = '已过期'
      clearInterval(timer)
    } else {
      countdown.value = `${String(Math.floor(left / 60)).padStart(2, '0')}:${String(left % 60).padStart(2, '0')}`
    }
  }
  tick()
  timer = setInterval(tick, 1000)
}

async function parse() {
  const content = text.value.trim()
  if (!content || !ledgerStore.currentId) return
  parsing.value = true
  result.value = null
  try {
    const data = await api.post('/ai/parse', { ledger_id: ledgerStore.currentId, text: content })
    draft.value = data
    items.value = (data.items || []).map(normalizeItem)
    startCountdown()
    loadRecentExpenses()
  } catch (e) {
    showError(e)
  } finally {
    parsing.value = false
  }
}

function buildConfirmItems() {
  return items.value.map((it) => {
    let when = it.transaction_at
    if (it.action === 'update' && it._iso && it.transaction_at === it._orig_date) when = it._iso
    return {
      action: it.action || 'create',
      target_transaction_id: it.action === 'update' ? it.target_transaction_id : null,
      type: it.type,
      amount: it.amount === null || it.amount === undefined || it.amount === '' ? null : String(it.amount),
      currency: it.currency,
      category_id: it.category_id || null,
      transaction_at: when,
      note: it.note || '',
      refund_of_id: it.type === 'refund' ? it.refund_of_id || null : null,
    }
  })
}

async function confirm() {
  if (!draft.value) return
  if (!items.value.length) {
    showWarn('至少保留一条账单')
    return
  }
  const missing = items.value.find((it) => it.amount === null || it.amount === undefined || it.amount === '')
  if (missing) {
    showWarn('有条目缺少金额，请先补全金额（缺金额的条目不会入账）')
    return
  }
  const needRefund = items.value.find((it) => it.type === 'refund' && !it.refund_of_id)
  if (needRefund) {
    showWarn('退款必须选择关联的原支出账单')
    return
  }
  confirming.value = true
  try {
    const data = await api.post('/ai/parse/confirm', { draft_id: draft.value.draft_id, items: buildConfirmItems() })
    result.value = { result: data }
    showSuccess(`已确认入账 ${data.count} 笔`)
    clearInterval(timer)
    draft.value = null
    items.value = []
    text.value = ''
  } catch (e: any) {
    // 后端校验失败时保留草稿与用户编辑，方便修正后重试
    if (e?.details?.remaining_refundable !== undefined) {
      showError({ message: `${e.message}` })
    } else {
      showError(e)
    }
  } finally {
    confirming.value = false
  }
}

async function cancelDraft() {
  if (!draft.value) return
  try {
    await api.post('/ai/parse/cancel', { draft_id: draft.value.draft_id })
  } catch {
    /* 已过期/已处理时忽略，直接清理界面 */
  }
  clearInterval(timer)
  draft.value = null
  items.value = []
  countdown.value = ''
}

function onKeydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
    e.preventDefault()
    parse()
  }
}

watch(
  () => ledgerStore.currentId,
  async () => {
    draft.value = null
    items.value = []
    result.value = null
    await loadBase()
  },
)

onMounted(loadBase)
onBeforeUnmount(() => clearInterval(timer))
</script>

<style scoped>
.examples {
  gap: 6px;
  max-width: 100%;
}

.example-chip {
  cursor: pointer;
  transition: all 0.15s;
}

.example-chip:hover {
  background: #ffeaa6;
}

.warn-item {
  margin-bottom: 8px;
}

.warn-item:last-child {
  margin-bottom: 0;
}

.draft-title {
  font-size: 15px;
}

.clarify-box {
  background: #fff8e6;
  border: 1px dashed #f0c36d;
  border-radius: 12px;
  padding: 12px 14px;
}

.clarify-title {
  font-weight: 700;
  display: flex;
  align-items: center;
  gap: 5px;
  color: #8a5a00;
}

.clarify-msg {
  margin-top: 4px;
  font-size: 13px;
  line-height: 1.6;
}

.cand-row {
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 6px 8px;
  background: #fff;
  border-radius: 8px;
  margin-bottom: 5px;
  font-size: 13px;
}

.items-wrap {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.mb-6 {
  margin-bottom: 6px;
}

.mb-8 {
  margin-bottom: 8px;
}

.mb-0 {
  margin-bottom: 0;
}

.item-card {
  border: 1px solid var(--yl-line);
  border-radius: 14px;
  padding: 12px 14px;
  background: #fffdf8;
}

.item-head {
  gap: 8px;
}

.item-idx {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  background: var(--yl-yellow-soft);
  color: #7a5600;
  font-size: 12px;
  font-weight: 700;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}

.update-before {
  background: #fff3d6;
  border-radius: 8px;
  padding: 6px 10px;
  font-size: 12px;
  color: #7a5600;
}

.form-grid {
  display: grid;
  grid-template-columns: 1.35fr 0.9fr 0.8fr 1fr 1fr 1.3fr;
  gap: 10px;
}

.item-form :deep(.el-form-item) {
  margin-bottom: 4px;
}

.item-form :deep(.el-form-item__label) {
  font-size: 12px;
  color: var(--yl-muted);
  margin-bottom: 2px;
  line-height: 18px;
}

.amount-input :deep(.el-input__inner) {
  text-align: left;
  font-weight: 700;
}

.w-full {
  width: 100%;
}

.refund-opt {
  font-size: 13px;
}

.totals-box {
  background: #fffaf0;
  border-radius: 12px;
  padding: 10px 12px;
  border: 1px solid var(--yl-line);
}

.total-chip {
  background: #fff;
  border: 1px solid #f0e2bd;
  border-radius: 8px;
  padding: 4px 10px;
  font-size: 12px;
  font-weight: 600;
}

.tips {
  line-height: 1.7;
}

.recent-row {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 9px 4px;
  border-bottom: 1px dashed var(--yl-line);
  cursor: pointer;
}

.recent-row:last-child {
  border-bottom: none;
}

@media (max-width: 1024px) {
  .form-grid {
    grid-template-columns: repeat(3, 1fr);
  }
}

@media (max-width: 768px) {
  .form-grid {
    grid-template-columns: repeat(2, 1fr);
  }

  .fi-note {
    grid-column: span 2;
  }

  .item-card {
    padding: 10px;
  }
}
</style>
