const ACCESS_KEY = 'yl_access_token'
const REFRESH_KEY = 'yl_refresh_token'

export const tokenStore = {
  get access(): string {
    return localStorage.getItem(ACCESS_KEY) || ''
  },
  get refresh(): string {
    return localStorage.getItem(REFRESH_KEY) || ''
  },
  set(access: string, refresh?: string) {
    localStorage.setItem(ACCESS_KEY, access)
    if (refresh) localStorage.setItem(REFRESH_KEY, refresh)
  },
  clear() {
    localStorage.removeItem(ACCESS_KEY)
    localStorage.removeItem(REFRESH_KEY)
  },
}
