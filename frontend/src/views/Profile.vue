<template>
  <div class="page">
    <div class="page-head">
      <div>
        <h2 class="page-title">个人中心</h2>
        <div class="page-sub">管理你的账号资料、登录密码与默认偏好设置。</div>
      </div>
    </div>

    <div class="profile-grid">
      <div class="col">
        <!-- 资料 -->
        <div class="card">
          <div class="card-title">个人资料</div>
          <div class="flex mb-16">
            <span class="big-avatar">{{ initial }}</span>
            <div>
              <div class="p-name">{{ auth.user?.username }}</div>
              <div class="muted small">{{ auth.user?.email }} · {{ auth.isAdmin ? '平台管理员' : '普通用户' }}</div>
              <div class="muted small">注册于 {{ fmtDateTime(auth.user?.created_at) }}</div>
            </div>
          </div>
          <el-form label-position="top">
            <el-form-item label="用户名">
              <el-input v-model="profile.username" maxlength="30" placeholder="3-30 位中文、字母、数字或下划线" />
            </el-form-item>
            <el-form-item label="邮箱">
              <el-input v-model="profile.email" placeholder="用于登录" />
            </el-form-item>
            <el-form-item label="头像链接（可选）">
              <el-input v-model="profile.avatar_url" placeholder="https://... 图片地址" maxlength="500" />
            </el-form-item>
            <el-button type="primary" :loading="savingProfile" @click="saveProfile">保存资料</el-button>
          </el-form>
        </div>

        <!-- 修改密码 -->
        <div class="card mt-16">
          <div class="card-title">修改密码</div>
          <el-form ref="pwdFormRef" :model="pwd" :rules="pwdRules" label-position="top">
            <el-form-item label="原密码" prop="old_password">
              <el-input v-model="pwd.old_password" type="password" show-password autocomplete="current-password" />
            </el-form-item>
            <el-form-item label="新密码" prop="new_password">
              <el-input v-model="pwd.new_password" type="password" show-password placeholder="8-64 位，不能与原密码相同" autocomplete="new-password" />
            </el-form-item>
            <el-form-item label="确认新密码" prop="confirm">
              <el-input v-model="pwd.confirm" type="password" show-password autocomplete="new-password" />
            </el-form-item>
            <el-button type="primary" :loading="savingPwd" @click="changePassword">修改密码</el-button>
            <div class="muted small mt-8">修改成功后所有已登录设备都会被强制退出，需要重新登录。</div>
          </el-form>
        </div>
      </div>

      <div class="col">
        <!-- 偏好设置 -->
        <div class="card">
          <div class="card-title">偏好设置</div>
          <el-form label-position="top">
            <el-form-item label="默认本位币（新建账本时使用）">
              <el-select v-model="prefs.default_currency" class="w-full">
                <el-option v-for="c in currencies" :key="c" :label="`${c} · ${currencyName(c)}`" :value="c" />
              </el-select>
            </el-form-item>
            <el-form-item label="默认时区（新建账本时使用）">
              <el-select v-model="prefs.timezone" filterable allow-create class="w-full">
                <el-option v-for="t in timezones" :key="t" :label="t" :value="t" />
              </el-select>
            </el-form-item>
            <el-form-item label="默认周起始日（新建账本时使用）">
              <el-radio-group v-model="prefs.week_start_day">
                <el-radio-button :value="1">周一</el-radio-button>
                <el-radio-button :value="0">周日</el-radio-button>
              </el-radio-group>
            </el-form-item>
            <div class="muted small mb-12">以上偏好只影响之后新建的账本；当前账本（{{ ledgerStore.current?.name }}）的币种、时区与周起始日可在「账本管理 → 编辑」中修改。</div>
            <el-button type="primary" :loading="savingPrefs" @click="savePrefs">保存偏好</el-button>
          </el-form>
        </div>

        <!-- 当前身份与退出 -->
        <div class="card mt-16">
          <div class="card-title">当前账本权限</div>
          <div v-if="ledgerStore.current">
            <div class="flex between mb-12">
              <span class="muted">账本</span>
              <strong>{{ ledgerStore.current.name }}</strong>
            </div>
            <div class="flex between mb-12">
              <span class="muted">我的角色</span>
              <el-tag :type="roleTagType(ledgerStore.myRole)" effect="light">{{ roleLabel(ledgerStore.myRole) }}</el-tag>
            </div>
            <div class="flex wrap" style="gap: 6px">
              <span v-if="ledgerStore.perm.can_add_transaction" class="chip">可记账</span>
              <span v-if="ledgerStore.perm.can_edit_others" class="chip">可修改他人账单</span>
              <span v-if="ledgerStore.perm.can_manage_members" class="chip">可管理成员</span>
              <span v-if="ledgerStore.perm.can_manage_budget" class="chip">可设置预算</span>
              <span v-if="ledgerStore.perm.can_invite" class="chip">可邀请成员</span>
              <span v-if="ledgerStore.perm.can_delete_ledger" class="chip">可删除账本</span>
            </div>
          </div>
          <div v-else class="muted">尚未选择账本</div>
          <hr class="divider" />
          <el-button type="danger" plain class="w-full" @click="doLogout"><el-icon><SwitchButton /></el-icon>退出登录</el-button>
        </div>

        <div class="card mt-16 about">
          <div class="card-title">关于小黄账</div>
          <div class="muted small" style="line-height: 1.9">
            小黄账（Yellow Ledger）是一款多用户智能记账 Web 应用，支持自然语言记账、个人/共享账本、多币种收入支出与退款、预算预警、统计分析、AI 财务助手与周报月报。<br />
            AI 只负责理解与表达，金额计算、退款余额与统计口径全部由后端校验。<br />
            当前版本：V1.0
          </div>
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import type { FormInstance, FormRules } from 'element-plus'
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { api } from '../api/http'
import { tokenStore } from '../api/token'
import { useAuthStore } from '../stores/auth'
import { useLedgerStore } from '../stores/ledger'
import { CURRENCIES, CURRENCY_CODES, fmtDateTime, roleLabel, roleTagType } from '../utils/format'
import { showError, showSuccess, showWarn } from '../utils/ui'

const router = useRouter()
const auth = useAuthStore()
const ledgerStore = useLedgerStore()

const currencies = CURRENCY_CODES
const currencyName = (c: string) => CURRENCIES.find((x) => x.code === c)?.name || c
const timezones = [
  'Asia/Shanghai', 'Asia/Hong_Kong', 'Asia/Tokyo', 'Asia/Singapore', 'Asia/Bangkok',
  'Europe/London', 'Europe/Paris', 'America/New_York', 'America/Los_Angeles',
  'Australia/Sydney', 'UTC',
]

const initial = computed(() => (auth.user?.username || '?').slice(0, 1).toUpperCase())

// ---- 资料 ----
const savingProfile = ref(false)
const profile = reactive({ username: '', email: '', avatar_url: '' })

function initProfile() {
  profile.username = auth.user?.username || ''
  profile.email = auth.user?.email || ''
  profile.avatar_url = auth.user?.avatar_url || ''
}

async function saveProfile() {
  if (!profile.username.trim()) {
    showWarn('用户名不能为空')
    return
  }
  savingProfile.value = true
  try {
    const data = await api.put('/users/profile', {
      username: profile.username.trim(),
      email: profile.email.trim(),
      avatar_url: profile.avatar_url.trim() || null,
    })
    auth.user = data
    showSuccess('资料已更新')
  } catch (e) {
    showError(e)
  } finally {
    savingProfile.value = false
  }
}

// ---- 密码 ----
const pwdFormRef = ref<FormInstance>()
const savingPwd = ref(false)
const pwd = reactive({ old_password: '', new_password: '', confirm: '' })
const pwdRules: FormRules = {
  old_password: [{ required: true, message: '请输入原密码', trigger: 'blur' }],
  new_password: [
    { required: true, message: '请输入新密码', trigger: 'blur' },
    { min: 8, max: 64, message: '新密码长度需为 8-64 位', trigger: 'blur' },
  ],
  confirm: [
    { required: true, message: '请再次输入新密码', trigger: 'blur' },
    {
      validator: (_r, v, cb) => {
        if (v !== pwd.new_password) cb(new Error('两次输入的新密码不一致'))
        else cb()
      },
      trigger: 'blur',
    },
  ],
}

async function changePassword() {
  if (!pwdFormRef.value) return
  const ok = await pwdFormRef.value.validate().catch(() => false)
  if (!ok) return
  savingPwd.value = true
  try {
    await api.put('/users/password', { old_password: pwd.old_password, new_password: pwd.new_password })
    showSuccess('密码已修改，请重新登录')
    tokenStore.clear()
    auth.token = ''
    auth.user = null
    auth.loaded = false
    ledgerStore.reset()
    router.replace('/login')
  } catch (e) {
    showError(e)
  } finally {
    savingPwd.value = false
  }
}

// ---- 偏好 ----
const savingPrefs = ref(false)
const prefs = reactive<any>({ default_currency: 'CNY', timezone: 'Asia/Shanghai', week_start_day: 1 })

function initPrefs() {
  prefs.default_currency = auth.settings?.default_currency || 'CNY'
  prefs.timezone = auth.settings?.timezone || 'Asia/Shanghai'
  prefs.week_start_day = auth.settings?.week_start_day ?? 1
}

async function savePrefs() {
  savingPrefs.value = true
  try {
    const data = await api.put('/users/settings', {
      default_currency: prefs.default_currency,
      timezone: prefs.timezone,
      week_start_day: Number(prefs.week_start_day),
    })
    auth.settings = data
    showSuccess('偏好设置已保存')
  } catch (e) {
    showError(e)
  } finally {
    savingPrefs.value = false
  }
}

async function doLogout() {
  await auth.logout()
  ledgerStore.reset()
  router.replace('/login')
}

onMounted(async () => {
  initProfile()
  initPrefs()
  try {
    await auth.fetchMe()
    initProfile()
    initPrefs()
  } catch {
    /* 拦截器已处理 */
  }
})
</script>

<style scoped>
.profile-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  align-items: start;
}

.big-avatar {
  width: 54px;
  height: 54px;
  border-radius: 50%;
  background: linear-gradient(135deg, var(--yl-yellow), #f0b326);
  color: #3b2e05;
  font-size: 22px;
  font-weight: 800;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}

.p-name {
  font-size: 17px;
  font-weight: 800;
}

.w-full {
  width: 100%;
}

.about {
  background: #fffdf6;
}

@media (max-width: 900px) {
  .profile-grid {
    grid-template-columns: 1fr;
  }
}
</style>
