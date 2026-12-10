import { describe, expect, it } from 'vitest'

import { canMarkSettled, payoutHint } from '@/utils/settlement'

const base = { id: 's1', status: 'INITIATED', payoutStatus: 'UNPAID', payoutRef: '' }

describe('settlement payout gating', () => {
  it('blocks settling before payout is registered', () => {
    expect(canMarkSettled(base)).toBe(false)
    expect(payoutHint(base)).toBe('未登记出款')
  })

  it('allows settling after payout with a reference', () => {
    expect(canMarkSettled({ ...base, payoutStatus: 'PAID', payoutRef: 'BANK-1' })).toBe(true)
    expect(payoutHint({ ...base, payoutStatus: 'PAID' })).toBe('已登记出款')
  })

  it('does not allow re-settling an already settled ledger', () => {
    expect(canMarkSettled({ ...base, status: 'SETTLED', payoutStatus: 'PAID' })).toBe(false)
  })
})
