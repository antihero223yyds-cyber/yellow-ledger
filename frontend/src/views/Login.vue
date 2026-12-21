<template>
  <div class="auth-page">
    <div class="auth-card">
      <div class="auth-brand">
        <span class="auth-logo">账</span>
        <div>
          <h1 class="auth-title">小黄账</h1>
          <span class="muted small">Yellow Ledger · 智能记账</span>
        </div>
      </div>
      <p class="auth-sub">一句话记多笔收支，自动识别金额、日期、分类与币种；确认后才入账。</p>

      <el-alert v-if="expired" type="warning" :closable="false" show-icon class="mb-16" title="登录已过期或已在其他设备退出，请重新登录" />
      <el-alert v-if="disabled" type="error" :closable="false" show-icon class="mb-16" title="账号已被平台管理员禁用，请联系管理员" />

      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" size="large" @submit.prevent="submit">
        <el-form-item label="账号" prop="account">
          <el-input v-model="form.account" placeholder="用户名或邮箱" autocomplete="username" :prefix-icon="User" />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input
            v-model="form.password"
            type="password"
            placeholder="请输入密码"
            show-password
            autocomplete="current-password"
            :prefix-icon="Lock"
            @keyup.enter="submit"
          />
        </el-form-item>
        <el-button type="primary" size="large" class="w-full" :loading="loading" @click="submit">登录</el-button>
      </el-form>

      <div class="auth-tip">
        还没有账号？
        <router-link to="/register" class="link">使用邀请码注册</router-link>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { Lock, User } from '@element-plus/icons-vue'
import type { FormInstance, FormRules } from 'element-plus'
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useLedgerStore } from '../stores/ledger'
import { showError } from '../utils/ui'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const ledgerStore = useLedgerStore()

const formRef = ref<FormInstance>()
const form = reactive({ account: '', password: '' })
const rules: FormRules = {
  account: [{ required: true, message: '请输入用户名或邮箱', trigger: 'blur' }],
  password: [{ required: true, message: '请输入密码', trigger: 'blur' }],
}
const loading = ref(false)
const expired = ref(route.query.expired === '1')
const disabled = ref(route.query.disabled === '1')

async function submit() {
  if (!formRef.value) return
  const ok = await formRef.value.validate().catch(() => false)
  if (!ok) return
  loading.value = true
  try {
    await auth.login(form.account.trim(), form.password)
    await ledgerStore.loadLedgers()
    const redirect = typeof route.query.redirect === 'string' && route.query.redirect.startsWith('/') ? route.query.redirect : '/'
    router.replace(redirect)
  } catch (e) {
    showError(e)
  } finally {
    loading.value = false
  }
}

onMounted(() => {
  if (expired.value || disabled.value) {
    const url = new URL(window.location.href)
    url.searchParams.delete('expired')
    url.searchParams.delete('disabled')
    window.history.replaceState({}, '', url.toString())
  }
})
</script>

<style scoped>
.w-full {
  width: 100%;
}
</style>
