<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">管理后台</h2>
        <div class="page-sub">平台级管理：邀请码、用户状态、汇率与系统配置。平台管理员不能越权查看其他用户的账本明细。</div>
      </div>
    </div>

    <div v-if="!auth.isAdmin" class="card">
      <el-empty description="仅平台管理员可以访问管理后台" />
    </div>

    <div v-else class="card">
      <el-tabs v-model="tab" @tab-change="onTabChange">
        <!-- 平台概览 -->
        <el-tab-pane label="平台概览" name="overview">
          <div class="metric-grid" v-loading="overviewLoading">
            <div class="metric highlight"><div class="label">注册用户</div><div class="value">{{ overview?.total_users ?? '-' }}</div><div class="sub">启用中 {{ overview?.active_users ?? '-' }}</div></div>
            <div class="metric"><div class="label">有效账本</div><div class="value">{{ overview?.ledgers ?? '-' }}</div><div class="sub">未删除</div></div>
            <div class="metric"><div class="label">有效账单</div><div class="value">{{ overview?.transactions ?? '-' }}</div><div class="sub">未删除</div></div>
            <div class="metric"><div class="label">可用平台邀请码</div><div class="value">{{ overview?.active_platform_invitations ?? '-' }}</div><div class="sub">可继续注册</div></div>
            <div class="metric"><div class="label">近 7 天 AI 解析次数</div><div class="value">{{ overview?.ai_parse_7d ?? '-' }}</div><div class="sub">含成功与降级</div></div>
          </div>
          <div class="flex mt-16">
            <el-button @click="loadOverview"><el-icon><Refresh /></el-icon>刷新</el-button>
          </div>
        </el-tab-pane>

        <!-- 邀请码 -->
        <el-tab-pane label="邀请码" name="invitations">
          <div class="flex between wrap mb-12">
            <span class="muted small">新用户注册必须使用尚未撤销、未过期且剩余次数大于 0 的平台邀请码。</span>
            <el-button type="primary" size="small" @click="openInviteDialog"><el-icon><Plus /></el-icon>生成平台邀请码</el-button>
          </div>
          <el-table :data="platformInvites" size="small" v-loading="invLoading">
            <el-table-column label="邀请码" min-width="140">
              <template #default="{ row }"><span class="code-text">{{ row.code }}</span></template>
            </el-table-column>
            <el-table-column label="已用 / 总次数" min-width="110">
              <template #default="{ row }">{{ row.used_count }} / {{ row.max_uses }}</template>
            </el-table-column>
            <el-table-column label="状态" width="100">
              <template #default="{ row }">
                <el-tag size="small" :type="invStatusType(row.status)">{{ invStatusLabel(row.status) }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="有效期至" min-width="150">
              <template #default="{ row }">{{ fmtDateTime(row.expires_at) }}</template>
            </el-table-column>
            <el-table-column label="创建时间" min-width="150" class-name="hide-mobile-col">
              <template #default="{ row }">{{ fmtDateTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="150" fixed="right">
              <template #default="{ row }">
                <el-button text type="primary" size="small" @click="copyCode(row.code)">复制</el-button>
                <el-button v-if="row.status === 'active'" text type="danger" size="small" @click="revokeInvite(row)">撤销</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- 用户管理 -->
        <el-tab-pane label="用户管理" name="users">
          <div class="flex wrap mb-12">
            <el-input v-model="userQuery.keyword" placeholder="搜索用户名 / 邮箱" clearable style="width: 220px" @keyup.enter="searchUsers" />
            <el-select v-model="userQuery.status" placeholder="全部状态" clearable style="width: 130px">
              <el-option label="启用" value="active" />
              <el-option label="禁用" value="disabled" />
            </el-select>
            <el-button type="primary" @click="searchUsers"><el-icon><Search /></el-icon>查询</el-button>
          </div>
          <el-table :data="users" size="small" v-loading="usersLoading">
            <el-table-column prop="id" label="ID" width="60" />
            <el-table-column prop="username" label="用户名" min-width="120" />
            <el-table-column prop="email" label="邮箱" min-width="190" show-overflow-tooltip />
            <el-table-column label="身份" width="105">
              <template #default="{ row }">
                <el-tag v-if="row.is_platform_admin" size="small" type="warning" effect="dark">平台管理员</el-tag>
                <el-tag v-else size="small" type="info" effect="plain">普通用户</el-tag>
              </template>
            </el-table-column>
            <el-table-column prop="ledger_count" label="账本数" width="75" align="center" />
            <el-table-column label="状态" width="80">
              <template #default="{ row }">
                <el-tag size="small" :type="row.status === 'active' ? 'success' : 'danger'">{{ row.status === 'active' ? '启用' : '禁用' }}</el-tag>
              </template>
            </el-table-column>
            <el-table-column label="注册时间" min-width="150">
              <template #default="{ row }">{{ fmtDateTime(row.created_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="90" fixed="right">
              <template #default="{ row }">
                <el-button
                  v-if="!row.is_platform_admin && row.id !== auth.user?.id"
                  text
                  :type="row.status === 'active' ? 'danger' : 'primary'"
                  size="small"
                  @click="toggleUser(row)"
                >{{ row.status === 'active' ? '禁用' : '启用' }}</el-button>
                <span v-else class="muted small">—</span>
              </template>
            </el-table-column>
          </el-table>
          <div class="pager">
            <el-pagination v-model:current-page="userQuery.page" v-model:page-size="userQuery.page_size" :total="userTotal" layout="total, prev, pager, next" small background @current-change="loadUsers" />
          </div>
        </el-tab-pane>

        <!-- 汇率管理 -->
        <el-tab-pane label="汇率管理" name="rates">
          <el-alert type="info" :closable="false" show-icon class="mb-12"
            title="汇率用于多币种统计换算：1 单位基准币种 = rate 单位目标币种，取生效时间最新的记录作为快照。系统支持直接汇率和反向汇率（1/rate），不做跨币种三角换算；没有对应汇率时统计会以原币种单独展示，绝不按 1:1 折算。" />
          <div class="rate-form">
            <el-select v-model="rateForm.base_currency" placeholder="基准币种" style="width: 110px">
              <el-option v-for="c in currencies" :key="c" :label="c" :value="c" />
            </el-select>
            <span class="muted">→</span>
            <el-select v-model="rateForm.quote_currency" placeholder="目标币种" style="width: 110px">
              <el-option v-for="c in currencies" :key="c" :label="c" :value="c" />
            </el-select>
            <el-input v-model="rateForm.rate" placeholder="汇率，如 5.4（1 基准币 = ? 目标币）" style="width: 250px" />
            <el-input v-model="rateForm.source" placeholder="来源，如 manual / 银行牌价" style="width: 170px" />
            <el-date-picker v-model="rateForm.effective_at" type="datetime" value-format="YYYY-MM-DDTHH:mm:ss" placeholder="生效时间（默认现在）" style="width: 190px" />
            <el-button type="primary" :loading="savingRate" @click="createRate">保存汇率</el-button>
          </div>
          <el-table :data="rates" size="small" v-loading="ratesLoading" class="mt-12">
            <el-table-column prop="base_currency" label="基准币种" width="90" />
            <el-table-column prop="quote_currency" label="目标币种" width="90" />
            <el-table-column label="汇率" min-width="150">
              <template #default="{ row }"><span class="money">{{ row.rate }}</span></template>
            </el-table-column>
            <el-table-column prop="source" label="来源" min-width="110" />
            <el-table-column label="生效时间" min-width="150">
              <template #default="{ row }">{{ fmtDateTime(row.effective_at) }}</template>
            </el-table-column>
            <el-table-column label="操作" width="80">
              <template #default="{ row }">
                <el-button text type="danger" size="small" @click="removeRate(row)">删除</el-button>
              </template>
            </el-table-column>
          </el-table>
        </el-tab-pane>

        <!-- 系统设置 -->
        <el-tab-pane label="系统设置" name="settings">
          <div class="setting-grid">
            <div>
              <el-form label-position="top" v-loading="settingsLoading">
                <el-form-item label="站点名称">
                  <el-input v-model="settingsForm.site_name" maxlength="60" />
                </el-form-item>
                <el-form-item label="AI 功能开关">
                  <el-switch v-model="settingsForm.ai_enabled" active-text="开启" inactive-text="关闭" />
                  <div class="muted small mt-6" style="width: 100%">关闭后，智能记账解析/确认、AI 助手和周报月报接口都会返回 403；账单、预算、统计等基础功能不受影响。</div>
                </el-form-item>
                <el-form-item label="AI 解析日志保留天数">
                  <el-input-number v-model="settingsForm.ai_log_retention_days" :min="1" :max="3650" />
                  <div class="muted small mt-6" style="width: 100%">超过保留期的 AI 解析日志可通过下方按钮或命令行 <code>python -m app.cli purge-ai-logs</code> 清理。</div>
                </el-form-item>
                <div class="flex">
                  <el-button type="primary" :loading="savingSettings" @click="saveSettings">保存系统设置</el-button>
                  <el-button :loading="purging" @click="purgeLogs">清理过期 AI 日志</el-button>
                </div>
              </el-form>
            </div>
            <div class="info-box">
              <div class="card-title">运行环境信息（只读）</div>
              <div class="kv"><span class="muted">大模型服务</span><strong>{{ sysSettings?.llm?.configured ? `已配置 · ${sysSettings.llm.model}（${sysSettings.llm.source === 'database' ? '后台配置' : '环境变量'}）` : '未配置（仅本地规则 + 模板回答）' }}</strong></div>
              <div class="kv"><span class="muted">注册邀请制</span><strong>{{ sysSettings?.require_invite ? '开启（必须邀请码）' : '关闭' }}</strong></div>
              <div class="kv"><span class="muted">草稿有效期</span><strong>{{ sysSettings?.draft_ttl_minutes }} 分钟</strong></div>
              <div class="kv"><span class="muted">访问令牌有效期</span><strong>{{ sysSettings?.access_token_minutes }} 分钟</strong></div>
              <div class="kv"><span class="muted">支持币种</span><strong>{{ (sysSettings?.supported_currencies || []).join('、') }}</strong></div>
              <div class="muted small mt-12" style="line-height: 1.8">大模型 API Key 可在上方「大模型接入」中填写（加密保存、仅显示末四位），也可通过后端 <code>.env</code> 的 <code>LLM_*</code> 配置；JWT 密钥与数据库连接仍只保存在 <code>.env</code>，不会在页面中展示或修改。</div>
            </div>
          </div>

          <hr class="divider" />

          <!-- 大模型接入 -->
          <div class="llm-box">
            <div class="flex between wrap mb-12">
              <div>
                <strong style="font-size: 15px">大模型接入（AI 财务助手 / 智能解析润色）</strong>
                <div class="muted small mt-6">支持 DeepSeek、OpenAI 或任意 OpenAI 兼容接口（/chat/completions）。保存后立即生效，无需重启后端。</div>
              </div>
              <el-tag :type="sysSettings?.llm?.configured ? 'success' : 'warning'" effect="light">
                {{ sysSettings?.llm?.configured ? '已接入：' + sysSettings.llm.model : '未配置 · 当前使用本地规则与模板' }}
              </el-tag>
            </div>

            <el-alert v-if="sysSettings?.llm?.configured" type="success" :closable="false" show-icon class="mb-12"
              :title="`当前生效：${sysSettings.llm.model} · ${sysSettings.llm.base_url} · 密钥 ${sysSettings.llm.api_key_masked} · 来源：${sysSettings.llm.source === 'database' ? '管理后台配置（加密保存）' : '环境变量 .env'}`" />
            <el-alert v-else type="info" :closable="false" show-icon class="mb-12"
              title="尚未接入大模型：智能记账仅使用本地规则解析，AI 助手与周报月报使用统计事实模板回答。填写下方配置并保存后即可切换为大模型补全/润色。" />

            <div class="llm-grid">
              <div>
                <div class="llm-label">服务商预设</div>
                <el-select v-model="llmForm.preset" class="w-full" @change="applyLlmPreset">
                  <el-option v-for="pr in llmPresets" :key="pr.value" :label="pr.label" :value="pr.value" />
                </el-select>
              </div>
              <div>
                <div class="llm-label">模型名称</div>
                <el-input v-model="llmForm.model" placeholder="例如 deepseek-chat" maxlength="80" />
              </div>
              <div class="llm-span-2">
                <div class="llm-label">Base URL（OpenAI 兼容接口地址）</div>
                <el-input v-model="llmForm.base_url" placeholder="DeepSeek：https://api.deepseek.com ；OpenAI：https://api.openai.com/v1" maxlength="200" />
              </div>
              <div class="llm-span-2">
                <div class="llm-label">API Key（仅保存在本机数据库并加密；留空表示不修改已保存的密钥）</div>
                <el-input v-model="llmForm.api_key" type="password" show-password autocomplete="new-password"
                  :placeholder="sysSettings?.llm?.configured && sysSettings.llm.source === 'database' ? `已保存：${sysSettings.llm.api_key_masked}（留空保持不变，输入新值将覆盖）` : '粘贴你的 API Key，例如 sk-...'" maxlength="256" />
              </div>
              <div v-if="llmForm.preset === 'ollama'" class="llm-span-2">
                <div class="llm-label">本机 Ollama 模型（点击「读取本机模型」探测 Ollama 已下载的模型）</div>
                <div class="flex wrap">
                  <el-select v-model="llmForm.model" filterable allow-create placeholder="例如 qwen2.5-coder:7b" style="flex: 1; min-width: 200px">
                    <el-option v-for="m in ollamaModels" :key="m" :label="m" :value="m" />
                  </el-select>
                  <el-button :loading="loadingOllama" @click="loadOllamaModels">读取本机模型</el-button>
                </div>
                <div class="muted small mt-6">
                  Ollama 不校验密钥，API Key 占位值 <code>ollama-local</code> 即可；Base URL 固定为 <code>http://127.0.0.1:11434/v1</code>。使用前请保证 Ollama 正在运行（桌面应用或 <code>ollama serve</code>），本地 7B 模型生成较慢时可在后端 <code>.env</code> 调大 <code>LLM_TIMEOUT_SECONDS</code>。
                </div>
              </div>
            </div>

            <div class="flex wrap mt-12">
              <el-button type="primary" :loading="savingLlm" @click="saveLlm">保存并启用</el-button>
              <el-button :loading="testingLlm" @click="testLlm">测试连接</el-button>
              <el-button v-if="sysSettings?.llm?.source === 'database'" type="danger" plain :loading="clearingLlm" @click="clearLlm">清除已保存密钥</el-button>
              <span class="muted small" style="line-height: 32px">密钥不会在页面回显（仅显示末四位），也不会返回给普通用户。</span>
            </div>
            <div class="muted small mt-12" style="line-height: 1.9">
              说明：管理后台配置优先于 <code>backend/.env</code> 的 <code>LLM_API_KEY / LLM_BASE_URL / LLM_MODEL</code>。DeepSeek 官方文档：Base URL 填
              <code>https://api.deepseek.com</code>，模型填 <code>deepseek-chat</code>（或 <code>deepseek-reasoner</code>）。
              「测试连接」会真实调用一次模型接口（约 1-15 秒），不会改动账本数据。
            </div>
          </div>
        </el-tab-pane>
      </el-tabs>
    </div>

    <!-- 生成平台邀请码 -->
    <el-dialog v-model="inviteDialog" title="生成平台邀请码" width="420px" destroy-on-close>
      <el-form label-position="top">
        <el-form-item label="最多可使用次数（可注册人数）">
          <el-input-number v-model="inviteForm.max_uses" :min="1" :max="1000" class="w-full" />
        </el-form-item>
        <el-form-item label="有效期（小时）">
          <el-input-number v-model="inviteForm.expires_in_hours" :min="1" :max="8760" :step="24" class="w-full" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="inviteDialog = false">取消</el-button>
        <el-button type="primary" :loading="creatingInvite" @click="createInvite">生成</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { ElMessageBox } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'
import { api } from '../api/http'
import { useAuthStore } from '../stores/auth'
import { CURRENCY_CODES, fmtDateTime } from '../utils/format'
import { copyText, showError, showSuccess, showWarn } from '../utils/ui'

const auth = useAuthStore()
const currencies = CURRENCY_CODES
const tab = ref('overview')

// ---- 概览 ----
const overview = ref<any>(null)
const overviewLoading = ref(false)
async function loadOverview() {
  overviewLoading.value = true
  try {
    overview.value = await api.get('/admin/overview')
  } catch (e) {
    showError(e)
  } finally {
    overviewLoading.value = false
  }
}

// ---- 邀请码 ----
const platformInvites = ref<any[]>([])
const invLoading = ref(false)
const inviteDialog = ref(false)
const creatingInvite = ref(false)
const inviteForm = reactive({ max_uses: 1, expires_in_hours: 168 })

function invStatusLabel(s: string) {
  return ({ active: '有效', revoked: '已撤销', exhausted: '已用完' } as any)[s] || s
}
function invStatusType(s: string) {
  return ({ active: 'success', revoked: 'info', exhausted: 'warning' } as any)[s] || 'info'
}
async function loadInvites() {
  invLoading.value = true
  try {
    platformInvites.value = await api.get('/admin/invitations')
  } catch (e) {
    showError(e)
  } finally {
    invLoading.value = false
  }
}
function openInviteDialog() {
  Object.assign(inviteForm, { max_uses: 1, expires_in_hours: 168 })
  inviteDialog.value = true
}
async function createInvite() {
  creatingInvite.value = true
  try {
    const inv = await api.post('/admin/invitations', { ...inviteForm })
    inviteDialog.value = false
    await loadInvites()
    await copyCode(inv.code)
    ElMessageBox.alert(`平台邀请码：${inv.code}\n可用 ${inv.max_uses} 次，有效期至 ${fmtDateTime(inv.expires_at)}。\n把它发给要注册的用户即可。`, '邀请码已生成', {
      confirmButtonText: '知道了',
      customStyle: { whiteSpace: 'pre-line' },
    })
  } catch (e) {
    showError(e)
  } finally {
    creatingInvite.value = false
  }
}
async function copyCode(code: string) {
  const ok = await copyText(code)
  if (ok) showSuccess('邀请码已复制')
  else showWarn('复制失败，请手动复制')
}
async function revokeInvite(row: any) {
  try {
    await ElMessageBox.confirm(`确认撤销邀请码 ${row.code} 吗？撤销后无法再用于注册。`, '撤销邀请码', { type: 'warning', confirmButtonText: '撤销', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await api.delete(`/admin/invitations/${row.id}`)
    showSuccess('邀请码已撤销')
    await loadInvites()
  } catch (e) {
    showError(e)
  }
}

// ---- 用户管理 ----
const users = ref<any[]>([])
const usersLoading = ref(false)
const userTotal = ref(0)
const userQuery = reactive({ keyword: '', status: '', page: 1, page_size: 10 })
async function loadUsers() {
  usersLoading.value = true
  try {
    const params: any = { page: userQuery.page, page_size: userQuery.page_size }
    if (userQuery.keyword.trim()) params.keyword = userQuery.keyword.trim()
    if (userQuery.status) params.status = userQuery.status
    const data = await api.get('/admin/users', params)
    users.value = data.items || []
    userTotal.value = data.total || 0
  } catch (e) {
    showError(e)
  } finally {
    usersLoading.value = false
  }
}
function searchUsers() {
  userQuery.page = 1
  loadUsers()
}
async function toggleUser(row: any) {
  const next = row.status === 'active' ? 'disabled' : 'active'
  if (next === 'disabled') {
    try {
      await ElMessageBox.confirm(`确认禁用用户 ${row.username} 吗？禁用后其所有登录令牌立即失效且无法登录。`, '禁用用户', { type: 'warning', confirmButtonText: '确认禁用', cancelButtonText: '取消' })
    } catch {
      return
    }
  }
  try {
    await api.put(`/admin/users/${row.id}/status`, { status: next })
    showSuccess(next === 'disabled' ? '用户已禁用' : '用户已启用')
    await loadUsers()
  } catch (e) {
    showError(e)
  }
}

// ---- 汇率 ----
const rates = ref<any[]>([])
const ratesLoading = ref(false)
const savingRate = ref(false)
const rateForm = reactive<any>({ base_currency: 'USD', quote_currency: 'CNY', rate: '', source: 'manual', effective_at: null })

async function loadRates() {
  ratesLoading.value = true
  try {
    rates.value = await api.get('/exchange-rates')
  } catch (e) {
    showError(e)
  } finally {
    ratesLoading.value = false
  }
}
async function createRate() {
  if (rateForm.base_currency === rateForm.quote_currency) {
    showWarn('基准币种与目标币种不能相同')
    return
  }
  const num = Number(rateForm.rate)
  if (!rateForm.rate || !Number.isFinite(num) || num <= 0) {
    showWarn('请输入大于 0 的汇率')
    return
  }
  savingRate.value = true
  try {
    const payload: any = {
      base_currency: rateForm.base_currency,
      quote_currency: rateForm.quote_currency,
      rate: String(rateForm.rate),
      source: rateForm.source || 'manual',
    }
    if (rateForm.effective_at) payload.effective_at = rateForm.effective_at
    await api.post('/exchange-rates', payload)
    showSuccess('汇率已保存')
    rateForm.rate = ''
    rateForm.effective_at = null
    await loadRates()
  } catch (e) {
    showError(e)
  } finally {
    savingRate.value = false
  }
}
async function removeRate(row: any) {
  try {
    await ElMessageBox.confirm(`确认删除汇率记录 ${row.base_currency} → ${row.quote_currency} = ${row.rate} 吗？`, '删除汇率', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' })
  } catch {
    return
  }
  try {
    await api.delete(`/exchange-rates/${row.id}`)
    showSuccess('汇率记录已删除')
    await loadRates()
  } catch (e) {
    showError(e)
  }
}

// ---- 系统设置 ----
const sysSettings = ref<any>(null)
const settingsLoading = ref(false)
const savingSettings = ref(false)
const purging = ref(false)
const settingsForm = reactive({ site_name: '小黄账', ai_enabled: true, ai_log_retention_days: 30 })

// ---- 大模型接入（DeepSeek / OpenAI / 自定义 OpenAI 兼容） ----
const llmPresets = [
  { value: 'deepseek', label: 'DeepSeek（深度求索）', base_url: 'https://api.deepseek.com', model: 'deepseek-chat' },
  { value: 'openai', label: 'OpenAI', base_url: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
  { value: 'ollama', label: 'Ollama（本机本地模型）', base_url: 'http://127.0.0.1:11434/v1', model: '' },
  { value: 'custom', label: '自定义（OpenAI 兼容接口）', base_url: '', model: '' },
]
const llmForm = reactive({ preset: 'deepseek', base_url: 'https://api.deepseek.com', model: 'deepseek-chat', api_key: '' })
const savingLlm = ref(false)
const testingLlm = ref(false)
const clearingLlm = ref(false)
const ollamaModels = ref<string[]>([])
const loadingOllama = ref(false)

function detectLlmPreset(baseUrl: string): string {
  const u = (baseUrl || '').toLowerCase()
  if (u.includes('deepseek')) return 'deepseek'
  if (u.includes('openai.com')) return 'openai'
  if (u.includes('11434') || u.includes('ollama')) return 'ollama'
  return 'custom'
}

function applyLlmPreset(value: string) {
  const preset = llmPresets.find((p) => p.value === value)
  if (preset && preset.base_url) {
    llmForm.base_url = preset.base_url
    llmForm.model = preset.model
  }
  if (value === 'ollama') {
    if (!llmForm.api_key.trim()) llmForm.api_key = 'ollama-local'
    loadOllamaModels()
  }
}

async function loadOllamaModels() {
  if (loadingOllama.value) return
  loadingOllama.value = true
  try {
    const base = llmForm.base_url || 'http://127.0.0.1:11434/v1'
    const data = await api.get('/admin/llm/ollama-models', { base_url: base })
    ollamaModels.value = data.models || []
    if (!data.reachable) {
      showWarn(data.message || '未检测到本机 Ollama 服务')
      return
    }
    if (!ollamaModels.value.length) {
      showWarn(data.message || '本机 Ollama 还没有下载模型')
      return
    }
    if (!ollamaModels.value.includes(llmForm.model)) llmForm.model = ollamaModels.value[0]
    showSuccess(`${data.message}，已选择 ${llmForm.model}`)
  } catch (e) {
    showError(e)
  } finally {
    loadingOllama.value = false
  }
}

function fillLlmForm(llm: any) {
  llmForm.api_key = ''
  if (llm?.configured) {
    llmForm.base_url = llm.base_url || ''
    llmForm.model = llm.model || ''
    llmForm.preset = detectLlmPreset(llm.base_url)
  }
}

async function loadSettings() {
  settingsLoading.value = true
  try {
    const data = await api.get('/admin/settings')
    sysSettings.value = data
    settingsForm.site_name = data.site_name
    settingsForm.ai_enabled = data.ai_enabled
    settingsForm.ai_log_retention_days = data.ai_log_retention_days
    fillLlmForm(data.llm)
  } catch (e) {
    showError(e)
  } finally {
    settingsLoading.value = false
  }
}

async function saveLlm() {
  if (!llmForm.base_url.trim() || !llmForm.model.trim()) {
    showWarn('请填写 Base URL 与模型名称')
    return
  }
  const payload: any = {
    llm_base_url: llmForm.base_url.trim(),
    llm_model: llmForm.model.trim(),
  }
  if (llmForm.api_key.trim()) payload.llm_api_key = llmForm.api_key.trim()
  savingLlm.value = true
  try {
    await api.put('/admin/settings', payload)
    showSuccess('大模型配置已保存并立即生效')
    await loadSettings()
  } catch (e) {
    showError(e)
  } finally {
    savingLlm.value = false
  }
}

async function testLlm() {
  const payload: any = {
    llm_base_url: llmForm.base_url.trim(),
    llm_model: llmForm.model.trim(),
  }
  if (llmForm.api_key.trim()) payload.llm_api_key = llmForm.api_key.trim()
  testingLlm.value = true
  try {
    const data = await api.post('/admin/llm/test', payload)
    showSuccess(`连接成功：${data.reply || '模型已响应'}`)
  } catch (e) {
    showError(e)
  } finally {
    testingLlm.value = false
  }
}

async function clearLlm() {
  try {
    await ElMessageBox.confirm('确认清除后台保存的 API Key 吗？清除后将回退到 .env 环境变量配置（若未配置则恢复本地规则与模板回答）。', '清除大模型密钥', {
      type: 'warning', confirmButtonText: '确认清除', cancelButtonText: '取消',
    })
  } catch {
    return
  }
  clearingLlm.value = true
  try {
    await api.put('/admin/settings', { llm_clear_api_key: true })
    showSuccess('已清除后台保存的大模型密钥')
    await loadSettings()
  } catch (e) {
    showError(e)
  } finally {
    clearingLlm.value = false
  }
}
async function saveSettings() {
  if (!settingsForm.site_name.trim()) {
    showWarn('站点名称不能为空')
    return
  }
  savingSettings.value = true
  try {
    await api.put('/admin/settings', {
      site_name: settingsForm.site_name.trim(),
      ai_enabled: !!settingsForm.ai_enabled,
      ai_log_retention_days: Number(settingsForm.ai_log_retention_days),
    })
    showSuccess('系统设置已保存')
    await loadSettings()
  } catch (e) {
    showError(e)
  } finally {
    savingSettings.value = false
  }
}
async function purgeLogs() {
  purging.value = true
  try {
    const data = await api.post('/admin/ai-logs/purge')
    showSuccess(`已清理 ${data.deleted} 条超过 ${data.older_than_days} 天的 AI 解析日志`)
  } catch (e) {
    showError(e)
  } finally {
    purging.value = false
  }
}

function onTabChange(name: any) {
  if (name === 'overview') loadOverview()
  else if (name === 'invitations') loadInvites()
  else if (name === 'users') loadUsers()
  else if (name === 'rates') loadRates()
  else if (name === 'settings') loadSettings()
}

onMounted(() => {
  if (auth.isAdmin) loadOverview()
})
</script>

<style scoped>
.code-text {
  font-family: Consolas, Menlo, monospace;
  font-weight: 700;
  letter-spacing: 0.6px;
  color: #7a5600;
}

.rate-form {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.pager {
  display: flex;
  justify-content: flex-end;
  margin-top: 12px;
}

.setting-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 20px;
  align-items: start;
}

.llm-box {
  background: #fffdf6;
  border: 1px solid var(--yl-line);
  border-radius: 14px;
  padding: 14px 16px;
}

.llm-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px 12px;
}

.llm-span-2 {
  grid-column: span 2;
}

.llm-label {
  font-size: 12px;
  color: var(--yl-muted);
  margin-bottom: 4px;
}

.info-box {
  background: #fffdf6;
  border: 1px solid var(--yl-line);
  border-radius: 14px;
  padding: 14px 16px;
}

.kv {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 8px 0;
  border-bottom: 1px dashed var(--yl-line);
  font-size: 13px;
  align-items: flex-start;
}

.kv strong {
  text-align: right;
  word-break: break-word;
}

.w-full {
  width: 100%;
}

.mt-6 {
  margin-top: 6px;
}

@media (max-width: 900px) {
  .setting-grid {
    grid-template-columns: 1fr;
  }
}

@media (max-width: 768px) {
  .llm-grid {
    grid-template-columns: 1fr;
  }

  .llm-span-2 {
    grid-column: span 1;
  }
}
</style>
