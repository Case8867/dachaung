import { beforeEach, describe, expect, it, vi } from 'vitest'

import { adminApi } from '@/api/admin'
import { getToken } from '@/api/client'
import { auth } from '@/stores/auth'

describe('auth store', () => {
  beforeEach(() => {
    auth.logout()
    vi.restoreAllMocks()
  })

  it('keeps the session when the account has a staff role', async () => {
    vi.spyOn(adminApi, 'login').mockResolvedValue({
      token: 'staff-token',
      role: 'user',
      user: { id: 'u1', name: '客服' },
    })
    vi.spyOn(adminApi, 'me').mockResolvedValue({
      id: 'u1',
      name: '客服',
      role: 'user',
      staffRole: 'support',
    })

    const me = await auth.login('13800138000', 'Demo@12345')
    expect(me.staffRole).toBe('support')
    expect(getToken()).toBe('staff-token')
    expect(auth.can(['admin', 'support'])).toBe(true)
    expect(auth.can(['admin', 'finance'])).toBe(false)
  })

  it('rejects accounts without a staff role and clears the token', async () => {
    vi.spyOn(adminApi, 'login').mockResolvedValue({
      token: 'user-token',
      role: 'user',
      user: { id: 'u2', name: '普通用户' },
    })
    vi.spyOn(adminApi, 'me').mockResolvedValue({
      id: 'u2',
      name: '普通用户',
      role: 'user',
      staffRole: '',
    })

    await expect(auth.login('13900139000', 'x')).rejects.toThrow('不是平台员工')
    expect(getToken()).toBe('')
    expect(auth.isLoggedIn).toBe(false)
  })

  it('restore drops an invalid session instead of leaving a stale role', async () => {
    vi.spyOn(adminApi, 'login').mockResolvedValue({
      token: 'stale',
      role: 'user',
      user: { id: 'u3', name: '审计' },
    })
    vi.spyOn(adminApi, 'me').mockResolvedValue({
      id: 'u3',
      name: '审计',
      role: 'user',
      staffRole: 'auditor',
    })
    await auth.login('1', '1')
    expect(auth.staffRole.value).toBe('auditor')

    auth.logout()
    expect(auth.isLoggedIn).toBe(false)
    expect(auth.staffRole.value).toBe('')
  })
})
