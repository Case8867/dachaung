export interface SettlementRow {
  id: string
  status: string
  payoutStatus: string
  payoutRef: string
}

/** 只有登记过实际出款，才允许把账本标记为已结算（后端同样会校验）。 */
export function canMarkSettled(row: SettlementRow): boolean {
  return row.status !== 'SETTLED' && row.payoutStatus === 'PAID'
}

export function payoutHint(row: SettlementRow): string {
  if (row.payoutStatus === 'PAID') return '已登记出款'
  return '未登记出款'
}
