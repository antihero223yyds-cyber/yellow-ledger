import { ElMessage } from 'element-plus'

export interface ToastOptions {
  duration?: number
}

export function showError(e: any, fallback = '操作失败，请稍后重试') {
  const msg = e?.message || fallback
  ElMessage({ type: 'error', message: msg, duration: 3600, showClose: true })
}

export function showSuccess(msg: string) {
  ElMessage({ type: 'success', message: msg, duration: 2200 })
}

export function showWarn(msg: string) {
  ElMessage({ type: 'warning', message: msg, duration: 3000 })
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    try {
      const ta = document.createElement('textarea')
      ta.value = text
      ta.style.position = 'fixed'
      ta.style.opacity = '0'
      document.body.appendChild(ta)
      ta.select()
      const ok = document.execCommand('copy')
      ta.remove()
      return ok
    } catch {
      return false
    }
  }
}

export function errorMessage(e: any, fallback = '操作失败') {
  return e?.message || fallback
}
