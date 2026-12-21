<template>
  <div class="auth-page">
    <div class="auth-card">
      <div class="auth-brand">
        <span class="auth-logo">账</span>
        <div>
          <h1 class="auth-title">创建小黄账账号</h1>
          <span class="muted small">注册后将自动获得一个个人账本</span>
        </div>
      </div>
      <p class="auth-sub">为防止滥用，注册需要平台管理员提供的邀请码。注册后可在「账本管理」中创建或加入共享账本。</p>

      <el-form ref="formRef" :model="form" :rules="rules" label-position="top" size="large" @submit.prevent="submit">
        <el-form-item label="用户名" prop="username">
          <el-input v-model="form.username" placeholder="3-30 位中文、字母、数字或下划线" maxlength="30" :prefix-icon="User" />
        </el-form-item>
        <el-form-item label="邮箱" prop="email">
          <el-input v-model="form.email" placeholder="用于登录与账号标识" :prefix-icon="Message" />
        </el-form-item>
        <el-form-item label="密码" prop="password">
          <el-input v-model="form.password" type="password" show-password placeholder="至少 8 位，建议包含字母和数字" autocomplete="new-password" :prefix-icon="Lock" />
        </el-form-item>
        <el-form-item label="确认密码" prop="confirm">
          <el-input v-model="form.confirm" type="password" show-password placeholder="再次输入密码" autocomplete="new-password" :prefix-icon="Lock" />
        </el-form-item>
        <el-form-item label="平台邀请码" prop="invite_code">
          <el-input v-model="form.invite_code" placeholder="例如 PTXXXXXXXX" maxlength="32" :prefix-icon="Key" />
        </el-form-item>
        <el-button type="primary" size="large" class="w-full" :loading="loading" @click="submit">注册并开始记账</el-button>
      </el-form>

      <div class="auth-tip">
        已有账号？
        <router-link to="/login" class="link">返回登录</router-link>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { Key, Lock, Message, User } from '@element-plus/icons-vue'
import type { FormInstance, FormRules } from 'element-plus'
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useAuthStore } from '../stores/auth'
import { useLedgerStore } from '../stores/ledger'
import { showError, showSuccess } from '../utils/ui'

const router = useRouter()
const auth = useAuthStore()
const ledgerStore = useLedgerStore()

const formRef = ref<FormInstance>()
const form = reactive({ username: '', email: '', password: '', confirm: '', invite_code: '' })
const loading = ref(false)

const rules: FormRules = {
  username: [
    { required: true, message: '请输入用户名', trigger: 'blur' },
    { min: 3, max: 30, message: '用户名长度需为 3-30 位', trigger: 'blur' },
    { pattern: /^[\u4e00-\u9fa5A-Za-z0-9_]+$/, message: '只能包含中文、字母、数字和下划线', trigger: 'blur' },
  ],
  email: [
    { required: true, message: '请输入邮箱', trigger: 'blur' },
    { type: 'email', message: '邮箱格式不正确', trigger: 'blur' },
  ],
  password: [
    { required: true, message: '请输入密码', trigger: 'blur' },
    { min: 8, max: 64, message: '密码长度需为 8-64 位', trigger: 'blur' },
  ],
  confirm: [
    { required: true, message: '请再次输入密码', trigger: 'blur' },
    {
      validator: (_r, value, cb) => {
        if (value !== form.password) cb(new Error('两次输入的密码不一致'))
        else cb()
      },
      trigger: 'blur',
    },
  ],
  invite_code: [{ required: true, message: '请输入平台邀请码', trigger: 'blur' }],
}

async function submit() {
  if (!formRef.value) return
  const ok = await formRef.value.validate().catch(() => false)
  if (!ok) return
  loading.value = true
  try {
    await auth.register({
      username: form.username.trim(),
      email: form.email.trim(),
      password: form.password,
      invite_code: form.invite_code.trim(),
    })
    await ledgerStore.loadLedgers()
    showSuccess('注册成功，欢迎使用小黄账')
    router.replace('/')
  } catch (e) {
    showError(e)
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.w-full {
  width: 100%;
}
</style>
