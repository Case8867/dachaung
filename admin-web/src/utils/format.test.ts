import { describe, expect, it } from 'vitest'

import { formatTime, money, parseYuanToCents, statusTagType } from '@/utils/format'

describe('money helpers', () => {
  it('formats integer cents as yuan with two decimals', () => {
    expect(money(19900)).toBe('¥199.00')
    expect(money(1)).toBe('¥0.01')
    expect(money(0)).toBe('¥0.00')
    expect(money(null)).toBe('¥0.00')
  })

  it('parses yuan input into integer cents without float drift', () => {
    expect(parseYuanToCents('259')).toBe(25900)
    expect(parseYuanToCents('0.1')).toBe(10)
    expect(parseYuanToCents('19.99')).toBe(1999)
    expect(parseYuanToCents('1.05')).toBe(105)
    expect(parseYuanToCents(199.9)).toBe(19990)
    // 超过两位小数直接拒绝，避免 1.005×100=100.4999 的浮点误差
    expect(parseYuanToCents('1.005')).toBe(0)
    expect(parseYuanToCents('0')).toBe(0)
    expect(parseYuanToCents('abc')).toBe(0)
    expect(parseYuanToCents('-3')).toBe(0)
  })

  it('renders backend UTC timestamps in Beijing time', () => {
    expect(formatTime('2026-12-09T02:30:00Z')).toBe('2026-12-09 10:30')
    expect(formatTime(null)).toBe('—')
  })

  it('maps statuses to tag types for the shared table styling', () => {
    expect(statusTagType('COMPLETED')).toBe('success')
    expect(statusTagType('AFTERSALE')).toBe('danger')
    expect(statusTagType('WAIT_PAYMENT')).toBe('warning')
    expect(statusTagType('IN_SERVICE')).toBe('primary')
    expect(statusTagType('whatever')).toBe('info')
  })
})
