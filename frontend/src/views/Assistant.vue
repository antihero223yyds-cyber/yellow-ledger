<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">AI 财务助手</h2>
        <div class="page-sub">所有回答都基于后端受控查询得到的统计事实；大模型只负责润色表达，不直接查库，也不会编造数字。</div>
      </div>
    </div>

    <div v-if="!ledgerStore.current" class="card">
      <el-empty description="请先创建或加入账本"><el-button type="primary" @click="router.push('/ledgers')">账本管理</el-button></el-empty>
    </div>

    <template v-else>
      <div class="card">
        <el-tabs v-model="tab">
          <!-- 财务问答 -->
          <el-tab-pane label="财务问答" name="chat">
            <div class="flex between wrap mb-12">
              <div class="conv-chips">
                <span class="chip conv-chip" :class="{ active: convId === null }" @click="newChat">＋ 新对话</span>
                <span
                  v-for="c in conversations"
                  :key="c.id"
                  class="chip conv-chip"
                  :class="{ active: convId === c.id }"
                  :title="c.title"
                  @click="selectConv(c.id)"
                >{{ c.title }}</span>
              </div>
            </div>

            <div ref="chatBox" class="chat-box">
              <div v-if="!messages.length" class="chat-hero">
                <div class="hero-icon">💡</div>
                <div class="hero-title">你可以这样问我</div>
                <div class="hero-sub">当前账本：{{ ledgerStore.current.name }}（{{ ledgerStore.current.base_currency }}）</div>
                <div class="suggest-grid">
                  <button v-for="q in suggestions" :key="q" type="button" class="suggest-item" @click="ask(q)">{{ q }}</button>
                </div>
              </div>

              <div v-for="(m, idx) in messages" :key="m.id || idx" class="msg-row" :class="m.role">
                <div class="msg-avatar">{{ m.role === 'user' ? '我' : '账' }}</div>
                <div class="msg-bubble">
                  <div class="msg-text">{{ m.content }}</div>
                  <div v-if="m.role === 'assistant' && m.facts" class="msg-foot">
                    <span v-if="m.generated_by" class="muted small">{{ m.generated_by === 'llm' ? '大模型基于统计事实润色' : '统计事实模板回答' }}</span>
                    <span class="link small" @click="toggleFacts(m)">{{ expanded.has(m) ? '收起统计依据' : '查看统计依据' }}</span>
                  </div>
                  <pre v-if="m.role === 'assistant' && m.facts && expanded.has(m)" class="facts-pre">{{ pretty(m.facts) }}</pre>
                </div>
              </div>

              <div v-if="sending" class="msg-row assistant">
                <div class="msg-avatar">账</div>
                <div class="msg-bubble"><div class="msg-text muted">正在基于账本数据计算…</div></div>
              </div>
            </div>

            <div class="ask-box">
              <el-input
                v-model="input"
                type="textarea"
                :rows="2"
                resize="none"
                maxlength="500"
                placeholder="例如：我这个月一共花了多少钱？ / 距离预算还剩多少钱？ / 帮我总结本月消费"
                @keydown="onKeydown"
              />
              <el-button type="primary" :loading="sending" :disabled="!input.trim()" @click="ask()">
                <el-icon><Promotion /></el-icon><span>发送</span>
              </el-button>
            </div>
            <div class="muted small mt-8">Enter 发送，Shift + Enter 换行。账本数据仅做只读统计，助手不能也不会直接修改你的账单。</div>
          </el-tab-pane>

          <!-- 周报月报 -->
          <el-tab-pane label="周报 / 月报" name="reports">
            <div class="flex between wrap mb-12" style="gap: 10px">
              <div class="flex wrap" style="gap: 6px">
                <span class="muted small">历史报告：</span>
                <span v-if="!reportConvs.length" class="muted small">暂无</span>
                <span
                  v-for="r in reportConvs"
                  :key="r.id"
                  class="chip conv-chip"
                  :class="{ active: activeReport && activeReport.conversation_id === r.id }"
                  :title="r.title"
                  @click="openReport(r.id)"
                >{{ r.title }}</span>
              </div>
              <div class="flex">
                <el-select v-model="reportPeriod" size="small" style="width: 100px">
                  <el-option label="月报" value="month" />
                  <el-option label="周报" value="week" />
                </el-select>
                <el-button type="primary" size="small" :loading="generating" @click="generateReport">
                  <el-icon><Document /></el-icon><span>生成{{ reportPeriod === 'month' ? '月报' : '周报' }}</span>
                </el-button>
              </div>
            </div>

            <div v-if="!activeReport" class="empty-tip">
              还没有生成或选择报告。点击右上角「生成月报 / 周报」，系统会基于本期收支、分类、上期对比、预算执行与异常变化生成总结。
            </div>

            <div v-else class="report-wrap" v-loading="loadingReport">
              <div class="flex between wrap">
                <strong class="report-title">{{ activeReport.title }}</strong>
                <span class="muted small">{{ activeReport.generated_by === 'llm' ? '大模型基于统计事实生成' : '统计事实模板生成' }}</span>
              </div>
              <div class="report-body">{{ activeReport.content }}</div>

              <template v-if="activeReport.facts">
                <div class="metric-grid mt-12">
                  <div class="metric"><div class="label">净支出</div><div class="value">{{ fmtMoney(activeReport.facts.overview.net_expense, activeReport.facts.currency) }}</div></div>
                  <div class="metric"><div class="label">收入</div><div class="value amount-income">{{ fmtMoney(activeReport.facts.overview.income, activeReport.facts.currency) }}</div></div>
                  <div class="metric"><div class="label">支出 / 退款</div><div class="value">{{ fmtMoney(activeReport.facts.overview.expense, activeReport.facts.currency) }}</div><div class="sub">退款 {{ fmtMoney(activeReport.facts.overview.refund, activeReport.facts.currency) }}</div></div>
                  <div class="metric">
                    <div class="label">净支出较上期</div>
                    <div class="value" :class="Number(activeReport.facts.deltas.net_expense.delta) > 0 ? 'amount-expense' : 'amount-income'">
                      {{ fmtMoney(activeReport.facts.deltas.net_expense.delta, activeReport.facts.currency) }}
                    </div>
                    <div class="sub">{{ activeReport.facts.deltas.net_expense.delta_percent === null ? '上期为 0' : activeReport.facts.deltas.net_expense.delta_percent + '%' }}</div>
                  </div>
                </div>
                <div class="mt-12 flex between">
                  <span class="muted small">分类、预算、异常变化等完整事实见下方。</span>
                  <span class="link small" @click="showReportFacts = !showReportFacts">{{ showReportFacts ? '收起事实 JSON' : '查看事实 JSON' }}</span>
                </div>
                <pre v-if="showReportFacts" class="facts-pre">{{ pretty(activeReport.facts) }}</pre>
              </template>
            </div>
          </el-tab-pane>
        </el-tabs>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/http'
import { useLedgerStore } from '../stores/ledger'
import { fmtMoney } from '../utils/format'
import { showError, showSuccess } from '../utils/ui'

const router = useRouter()
const ledgerStore = useLedgerStore()

const suggestions = [
  '我这个月一共花了多少钱？',
  '本月餐饮支出是多少？',
  '娱乐消费占比多少？',
  '哪一天消费最高？',
  '距离预算还剩多少钱？',
  '按目前速度月底可能花多少？',
  '最近消费是否增加？',
  '帮我总结本月消费',
]

const tab = ref<'chat' | 'reports'>('chat')
const conversations = ref<any[]>([])
const convId = ref<number | null>(null)
const messages = ref<any[]>([])
const input = ref('')
const sending = ref(false)
const chatBox = ref<HTMLDivElement | null>(null)
const expanded = ref(new Set<any>())

const reportConvs = ref<any[]>([])
const reportPeriod = ref<'month' | 'week'>('month')
const generating = ref(false)
const loadingReport = ref(false)
const activeReport = ref<any>(null)
const showReportFacts = ref(false)

function pretty(obj: any): string {
  try {
    return JSON.stringify(obj, null, 2)
  } catch {
    return String(obj)
  }
}

function toggleFacts(m: any) {
  const next = new Set(expanded.value)
  if (next.has(m)) next.delete(m)
  else next.add(m)
  expanded.value = next
}

async function scrollBottom() {
  await nextTick()
  if (chatBox.value) chatBox.value.scrollTop = chatBox.value.scrollHeight
}

async function loadConversations() {
  if (!ledgerStore.currentId) return
  try {
    conversations.value = await api.get('/ai/conversations', {
      ledger_id: ledgerStore.currentId,
      conversation_type: 'assistant',
    })
  } catch {
    conversations.value = []
  }
}

async function loadReports() {
  if (!ledgerStore.currentId) return
  try {
    reportConvs.value = await api.get('/ai/conversations', {
      ledger_id: ledgerStore.currentId,
      conversation_type: 'report',
    })
  } catch {
    reportConvs.value = []
  }
}

function newChat() {
  convId.value = null
  messages.value = []
  expanded.value = new Set()
}

async function selectConv(id: number) {
  try {
    const data = await api.get(`/ai/conversations/${id}`)
    convId.value = id
    messages.value = data.messages || []
    expanded.value = new Set()
    tab.value = 'chat'
    scrollBottom()
  } catch (e) {
    showError(e)
  }
}

async function ask(text?: string) {
  const content = (text ?? input.value).trim()
  if (!content || sending.value || !ledgerStore.currentId) return
  sending.value = true
  const localUser = { id: `local-u-${Date.now()}`, role: 'user', content }
  messages.value.push(localUser)
  input.value = ''
  scrollBottom()
  try {
    const data = await api.post('/ai/assistant/chat', {
      ledger_id: ledgerStore.currentId,
      message: content,
      conversation_id: convId.value,
    })
    convId.value = data.conversation_id
    messages.value.push({
      id: data.message?.id || `local-a-${Date.now()}`,
      role: 'assistant',
      content: data.answer,
      facts: data.facts,
      generated_by: data.generated_by,
    })
    await loadConversations()
    scrollBottom()
  } catch (e) {
    // 失败时移除乐观插入的用户消息并恢复输入
    messages.value = messages.value.filter((m) => m !== localUser)
    input.value = content
    showError(e)
  } finally {
    sending.value = false
  }
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault()
    ask()
  }
}

async function generateReport() {
  if (!ledgerStore.currentId || generating.value) return
  generating.value = true
  try {
    const data = await api.post('/ai/reports', { ledger_id: ledgerStore.currentId, period: reportPeriod.value })
    activeReport.value = {
      conversation_id: data.conversation_id,
      title: `${data.label} · ${data.start_date} ~ ${data.end_date}`,
      content: data.report,
      facts: data.facts,
      generated_by: data.generated_by,
    }
    showReportFacts.value = false
    showSuccess(`${data.label}已生成`)
    await loadReports()
  } catch (e) {
    showError(e)
  } finally {
    generating.value = false
  }
}

async function openReport(id: number) {
  loadingReport.value = true
  try {
    const data = await api.get(`/ai/conversations/${id}`)
    const msg = (data.messages || [])[0]
    const facts = msg?.facts?.report || null
    activeReport.value = {
      conversation_id: id,
      title: data.title || '财务报告',
      content: msg?.content || '',
      facts,
      generated_by: facts ? undefined : undefined,
    }
    showReportFacts.value = false
  } catch (e) {
    showError(e)
  } finally {
    loadingReport.value = false
  }
}

async function resetForLedger() {
  newChat()
  activeReport.value = null
  tab.value = 'chat'
  await Promise.all([loadConversations(), loadReports()])
}

watch(
  () => ledgerStore.currentId,
  () => resetForLedger(),
)

onMounted(() => {
  loadConversations()
  loadReports()
})
</script>

<style scoped>
.conv-chips {
  display: flex;
  gap: 6px;
  flex-wrap: wrap;
  max-width: 100%;
}

.conv-chip {
  cursor: pointer;
  max-width: 180px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  display: inline-block;
  background: #faf3df;
}

.conv-chip.active {
  background: #ffe38f;
  color: #5a4200;
  font-weight: 700;
}

.chat-box {
  height: 430px;
  overflow-y: auto;
  background: #fffcf5;
  border: 1px solid var(--yl-line);
  border-radius: 14px;
  padding: 16px;
  display: flex;
  flex-direction: column;
  gap: 14px;
}

.chat-hero {
  text-align: center;
  padding: 10px 8px 4px;
}

.hero-icon {
  font-size: 30px;
}

.hero-title {
  font-weight: 800;
  font-size: 16px;
  margin-top: 4px;
}

.hero-sub {
  color: var(--yl-muted);
  font-size: 12px;
  margin: 4px 0 14px;
}

.suggest-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  max-width: 620px;
  margin: 0 auto;
}

.suggest-item {
  border: 1px solid #f0e0b8;
  background: #fff;
  border-radius: 10px;
  padding: 9px 10px;
  font-size: 13px;
  color: #5e4c20;
  cursor: pointer;
  text-align: left;
  transition: all 0.15s;
}

.suggest-item:hover {
  background: #fff4cc;
  border-color: #e9c65f;
}

.msg-row {
  display: flex;
  gap: 8px;
  align-items: flex-start;
}

.msg-row.user {
  flex-direction: row-reverse;
}

.msg-avatar {
  width: 30px;
  height: 30px;
  border-radius: 50%;
  background: var(--yl-yellow-soft);
  color: #7a5600;
  font-weight: 700;
  font-size: 12px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.msg-row.user .msg-avatar {
  background: #ffe08a;
}

.msg-bubble {
  max-width: 82%;
  background: #fff;
  border: 1px solid var(--yl-line);
  border-radius: 4px 14px 14px 14px;
  padding: 10px 12px;
  box-shadow: 0 2px 8px rgba(160, 120, 20, 0.04);
}

.msg-row.user .msg-bubble {
  background: #fff1bf;
  border-color: #f2d983;
  border-radius: 14px 4px 14px 14px;
}

.msg-text {
  white-space: pre-wrap;
  word-break: break-word;
  line-height: 1.7;
  font-size: 14px;
}

.msg-foot {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 10px;
  margin-top: 6px;
  padding-top: 6px;
  border-top: 1px dashed var(--yl-line);
  flex-wrap: wrap;
}

.facts-pre {
  margin: 8px 0 0;
  padding: 10px;
  background: #fbf7ec;
  border-radius: 8px;
  font-size: 11.5px;
  line-height: 1.55;
  max-height: 260px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
  color: #5c533f;
}

.ask-box {
  display: flex;
  gap: 10px;
  align-items: flex-end;
  margin-top: 12px;
}

.ask-box .el-textarea {
  flex: 1;
}

.report-wrap {
  min-height: 160px;
}

.report-title {
  font-size: 16px;
}

.report-body {
  margin-top: 12px;
  background: #fffcf5;
  border: 1px solid var(--yl-line);
  border-radius: 12px;
  padding: 14px 16px;
  white-space: pre-wrap;
  line-height: 1.85;
  font-size: 14px;
}

@media (max-width: 768px) {
  .chat-box {
    height: 56vh;
    padding: 12px;
  }

  .suggest-grid {
    grid-template-columns: 1fr;
  }

  .msg-bubble {
    max-width: 86%;
  }
}
</style>
