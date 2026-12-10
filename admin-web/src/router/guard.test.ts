import { beforeEach, describe, expect, it, vi } from 'vitest'

import { adminApi } from '@/api/admin'
import { guard } from '@/router/guard'
import { auth } from '@/stores/auth'

describe('route guard', () => {
  beforeEach(() => {
    auth.logout()
    vi.restoreAllMocks()
  })

  it('sends anonymous visitors to login with a redirect', async () => {
    const result = await guard({ meta: { roles: ['admin'] }, fullPath: '/orders' })
    expect(result).toEqual({ name: 'login', query: { redirect: '/orders' } })
  })

  it('blocks a support account from the finance page', async () => {
    vi.spyOn(adminApi, 'me').mockResolvedValue({
      id: 'u1',
      name: '客服',
      role: 'user',
      staffRole: 'support',
    })
    auth.state.token = 'token'
    const result = await guard({ meta: { roles: ['admin', 'finance'] }, fullPath: '/finance' })
    expect(result).toEqual({ name: 'forbidden', query: { from: '/finance' } })
  })

  it('lets a finance account open the finance page but not the directory', async () => {
    vi.spyOn(adminApi, 'me').mockResolvedValue({
      id: 'u2',
      name: '财务',
      role: 'user',
      staffRole: 'finance',
    })
    auth.state.token = 'token'
    expect(await guard({ meta: { roles: ['admin', 'finance'] }, fullPath: '/finance' })).toBe(true)
    expect(await guard({ meta: { roles: ['admin', 'operator'] }, fullPath: '/directory' })).toEqual({
      name: 'forbidden',
      query: { from: '/directory' },
    })
  })

  it('returns to login when the stored session is no longer valid', async () => {
    auth.state.token = 'expired'
    vi.spyOn(adminApi, 'me').mockRejectedValue(new Error('401'))
    const result = await guard({ meta: { roles: [] }, fullPath: '/' })
    expect(result).toEqual({ name: 'login', query: { redirect: '/' } })
  })
})
