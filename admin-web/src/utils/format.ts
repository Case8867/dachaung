export function money(cents: number | null | undefined): string {
  const value = Number(cents || 0)
  return `¥${(value / 100).toFixed(2)}`
}

/**
 * 元 → 整数分：用字符串拆分避免浮点误差（1.005 这类超过两位小数直接拒绝，
 * 交给界面提示，而不是悄悄四舍五入出错）。
 */
export function parseYuanToCents(input: string | number | null | undefined): number {
  const raw = String(input ?? '').trim()
  if (!/^\d+(\.\d{1,2})?$/.test(raw)) return 0
  const [yuan, cents = ''] = raw.split('.')
  const value = Number(yuan) * 100 + Number((cents + '00').slice(0, 2))
  return value > 0 ? value : 0
}

export function formatTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const local = new Date(date.getTime() + 8 * 3600 * 1000)
  return local.toISOString().replace('T', ' ').slice(0, 16)
}

export function todayString(): string {
  return new Date(Date.now() + 8 * 3600 * 1000).toISOString().slice(0, 10)
}

export const ORDER_STATUS_LABELS: Record<string, string> = {
  WAIT_PROVIDER: '待接单',
  WAIT_PAYMENT: '待支付',
  WAIT_SERVICE: '待服务',
  PROVIDER_EN_ROUTE: '陪诊师出发',
  ARRIVED: '已到院',
  IN_SERVICE: '服务中',
  PENDING_CONFIRM: '待确认完成',
  COMPLETED: '已完成',
  AFTERSALE: '售后中',
  CANCELLED: '已取消',
}

export const PAYMENT_STATUS_LABELS: Record<string, string> = {
  UNPAID: '未支付',
  PAYING: '支付中',
  PAID: '已支付',
  PARTIALLY_REFUNDED: '部分退款',
  REFUND_PENDING: '退款中',
  REFUNDED: '已退款',
  CLOSED: '已关闭',
}

export const REVIEW_STATUS_LABELS: Record<string, string> = {
  pending: '待审核',
  approved: '已通过',
  rejected: '已驳回',
}

export const SERVICE_STATUS_LABELS: Record<string, string> = {
  available: '可接单',
  paused: '已暂停',
}

export function statusTagType(status: string): 'success' | 'warning' | 'danger' | 'info' | 'primary' {
  if (['COMPLETED', 'PAID', 'approved', 'available', 'SETTLED'].includes(status)) return 'success'
  if (['AFTERSALE', 'CANCELLED', 'REFUNDED', 'rejected', 'CANCELED'].includes(status)) return 'danger'
  if (['WAIT_PAYMENT', 'WAIT_PROVIDER', 'pending', 'PARTIALLY_REFUNDED', 'REFUND_PENDING'].includes(status)) return 'warning'
  if (['IN_SERVICE', 'PENDING_CONFIRM', 'WAIT_SERVICE'].includes(status)) return 'primary'
  return 'info'
}
