export const CURRENCIES = [
  { code: 'CNY', symbol: '¥', name: '人民币' },
  { code: 'USD', symbol: '$', name: '美元' },
  { code: 'HKD', symbol: 'HK$', name: '港币' },
  { code: 'EUR', symbol: '€', name: '欧元' },
  { code: 'JPY', symbol: '¥', name: '日元' },
  { code: 'GBP', symbol: '£', name: '英镑' },
  { code: 'SGD', symbol: 'S$', name: '新加坡元' },
  { code: 'AUD', symbol: 'A$', name: '澳元' },
  { code: 'CAD', symbol: 'C$', name: '加元' },
  { code: 'KRW', symbol: '₩', name: '韩元' },
  { code: 'THB', symbol: '฿', name: '泰铢' },
  { code: 'MYR', symbol: 'RM', name: '林吉特' },
]

export const CURRENCY_CODES = CURRENCIES.map((c) => c.code)

export function currencySymbol(code: string): string {
  return CURRENCIES.find((c) => c.code === code)?.symbol || code
}

export function fmtMoney(value: any, currency = 'CNY', withSymbol = true): string {
  const num = Number(value ?? 0)
  const fixed = (Number.isFinite(num) ? num : 0).toLocaleString('zh-CN', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })
  return withSymbol ? `${currencySymbol(currency)}${fixed}` : fixed
}

export function fmtSigned(value: any, currency = 'CNY'): string {
  const num = Number(value ?? 0)
  const sign = num > 0 ? '+' : ''
  return `${sign}${fmtMoney(num, currency)}`
}

export function typeLabel(t: string): string {
  return t === 'expense' ? '支出' : t === 'income' ? '收入' : t === 'refund' ? '退款' : t
}

export function typeClass(t: string): string {
  return t === 'expense' ? 'type-expense' : t === 'income' ? 'type-income' : 'type-refund'
}

export function fmtDateTime(iso?: string | null): string {
  if (!iso) return '-'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  const p = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

export function fmtTime(iso?: string | null): string {
  if (!iso) return '-'
  const d = new Date(iso)
  const p = (n: number) => String(n).padStart(2, '0')
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`
}

export function pad(n: number): string {
  return String(n).padStart(2, '0')
}

export function dateStr(d: Date): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}

export function todayStr(): string {
  return dateStr(new Date())
}

export function monthStartStr(d = new Date()): string {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-01`
}

export function monthEndStr(d = new Date()): string {
  const last = new Date(d.getFullYear(), d.getMonth() + 1, 0)
  return dateStr(last)
}

export function addDays(d: Date, days: number): Date {
  const x = new Date(d)
  x.setDate(x.getDate() + days)
  return x
}

export function roleLabel(role: string): string {
  return ({ owner: '所有者', admin: '管理员', member: '普通成员', viewer: '只读成员' } as any)[role] || role
}

export function roleTagType(role: string): string {
  return ({ owner: 'danger', admin: 'warning', member: 'success', viewer: 'info' } as any)[role] || 'info'
}

export function budgetStatusLabel(s: string): string {
  return ({ normal: '正常', yellow: '接近上限', orange: '预警', exceeded: '已超支' } as any)[s] || s
}

export function budgetStatusClass(s: string): string {
  return `budget-${s}`
}

export function budgetPeriodLabel(p: string): string {
  return ({ day: '每日', week: '每周', month: '每月', custom: '自定义' } as any)[p] || p
}

export function auditActionLabel(a: string): string {
  return ({ create: '创建', update: '修改', delete: '删除', restore: '恢复' } as any)[a] || a
}

export function pct(v: any): string {
  const n = Number(v ?? 0)
  return `${n.toFixed(1)}%`
}
