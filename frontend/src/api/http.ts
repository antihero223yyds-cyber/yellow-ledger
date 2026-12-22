import axios from 'axios'
import { tokenStore } from './token'

export { tokenStore }

export class ApiError extends Error {
  code: number
  status: number
  details: any

  constructor(message: string, code = -1, status = 0, details: any = null) {
    super(message)
    this.name = 'ApiError'
    this.code = code
    this.status = status
    this.details = details
  }
}

// 接口基地址：本地开发默认走 Vite 代理（/api/v1）；部署到 Vercel 时通过环境变量
// VITE_API_BASE_URL 指向公网后端（例如 https://your-api.onrender.com/api/v1）
const API_BASE = (import.meta.env.VITE_API_BASE_URL || '/api/v1').replace(/\/+$/, '')

// Render 免费实例休眠后首次唤醒约 1 分钟，超时放宽到 75 秒
const http = axios.create({ baseURL: API_BASE, timeout: 75000 })

let refreshing: Promise<string | null> | null = null

async function refreshAccessToken(): Promise<string | null> {
  const rt = tokenStore.refresh
  if (!rt) return null
  try {
    const resp = await axios.post(`${API_BASE}/auth/refresh`, { refresh_token: rt }, { timeout: 30000 })
    const d = resp.data?.data
    if (d?.access_token) {
      tokenStore.set(d.access_token, d.refresh_token)
      return d.access_token
    }
  } catch {
    /* ignore */
  }
  return null
}

function redirectToLogin(query: string) {
  if (!location.pathname.startsWith('/login')) {
    const back = encodeURIComponent(location.pathname + location.search)
    location.href = `/login?${query}&redirect=${back}`
  }
}

http.interceptors.request.use((cfg) => {
  const t = tokenStore.access
  if (t) cfg.headers.Authorization = `Bearer ${t}`
  return cfg
})

http.interceptors.response.use(
  (resp) => {
    if (resp.config.responseType === 'blob') return resp as any
    const body = resp.data
    if (body && typeof body === 'object' && 'code' in body) {
      if (body.code === 0) return body.data
      return Promise.reject(new ApiError(body.message || '请求失败', body.code, resp.status, body.details))
    }
    return body
  },
  async (error) => {
    const response = error?.response
    const config = error?.config || {}
    let body: any = response?.data
    if (body instanceof Blob) {
      try {
        body = JSON.parse(await body.text())
      } catch {
        body = null
      }
    }
    const isTimeout = error?.code === 'ECONNABORTED' || /timeout/i.test(error?.message || '')
    const fallback = isTimeout
      ? '请求超时：云端免费实例休眠后首次唤醒约需 1 分钟，请稍候重试'
      : '网络异常，请检查网络连接或后端服务是否可访问'
    const err = new ApiError(
      body?.message || (response ? `请求失败（${response.status}）` : fallback),
      body?.code ?? -1,
      response?.status ?? 0,
      body?.details ?? null,
    )

    if (response?.status === 403 && body?.code === 40310) {
      tokenStore.clear()
      redirectToLogin('disabled=1')
      return Promise.reject(err)
    }

    // 这些认证接口自身不触发“刷新令牌并重试”，避免递归；
    // 注意 /auth/me 不在此列：它需要支持用刷新令牌续期后重试一次。
    const url = String(config.url || '')
    const noRefresh = ['/auth/login', '/auth/register', '/auth/refresh', '/auth/logout'].some((p) =>
      url.startsWith(p),
    )
    if (response?.status === 401 && config && !config._retry && !noRefresh) {
      config._retry = true
      if (!refreshing) {
        refreshing = refreshAccessToken().finally(() => {
          setTimeout(() => (refreshing = null), 0)
        })
      }
      const newToken = await refreshing
      if (newToken) {
        config.headers = config.headers || {}
        config.headers.Authorization = `Bearer ${newToken}`
        return http(config)
      }
      // 刷新失败：清除本地所有失效令牌，避免路由守卫带着坏令牌反复请求
      tokenStore.clear()
      redirectToLogin('expired=1')
    }
    return Promise.reject(err)
  },
)

export const api = {
  get<T = any>(url: string, params?: any): Promise<T> {
    return http.get(url, { params }) as any
  },
  post<T = any>(url: string, data?: any, params?: any): Promise<T> {
    return http.post(url, data ?? {}, { params }) as any
  },
  put<T = any>(url: string, data?: any): Promise<T> {
    return http.put(url, data ?? {}) as any
  },
  delete<T = any>(url: string): Promise<T> {
    return http.delete(url) as any
  },
  async download(url: string, params?: any, fallbackName = 'export.csv') {
    const resp: any = await http.get(url, { params, responseType: 'blob' })
    const disposition = resp.headers?.['content-disposition'] || ''
    const match = /filename="?([^";]+)"?/.exec(disposition)
    const filename = match ? match[1] : fallbackName
    const blobUrl = URL.createObjectURL(resp.data)
    const a = document.createElement('a')
    a.href = blobUrl
    a.download = filename
    document.body.appendChild(a)
    a.click()
    a.remove()
    setTimeout(() => URL.revokeObjectURL(blobUrl), 2000)
  },
}
