import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api } from '../api/http'
import { tokenStore } from '../api/token'

export const useAuthStore = defineStore('auth', () => {
  const token = ref(tokenStore.access)
  const user = ref<any>(null)
  const settings = ref<any>({ default_currency: 'CNY', timezone: 'Asia/Shanghai', week_start_day: 1 })
  const loaded = ref(false)

  const isAdmin = computed(() => !!user.value?.is_platform_admin)

  function applyAuth(data: any) {
    tokenStore.set(data.access_token, data.refresh_token)
    token.value = data.access_token
    user.value = data.user
    settings.value = data.settings || settings.value
    loaded.value = true
  }

  async function login(account: string, password: string) {
    const data = await api.post('/auth/login', { account, password })
    applyAuth(data)
    return data
  }

  async function register(payload: { username: string; email: string; password: string; invite_code?: string }) {
    const data = await api.post('/auth/register', payload)
    applyAuth(data)
    return data
  }

  async function fetchMe() {
    if (!tokenStore.access) return null
    const data = await api.get('/auth/me')
    user.value = data.user
    settings.value = data.settings
    token.value = tokenStore.access
    loaded.value = true
    return data
  }

  async function logout() {
    try {
      await api.post('/auth/logout', { refresh_token: tokenStore.refresh })
    } catch {
      /* 即使接口失败也在本地清理 */
    }
    tokenStore.clear()
    token.value = ''
    user.value = null
    loaded.value = false
  }

  return { token, user, settings, loaded, isAdmin, login, register, fetchMe, logout, applyAuth }
})
