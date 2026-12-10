import { describe, expect, it, vi } from 'vitest'

import { ApiError, getToken, request, setToken } from '@/api/client'

function mockFetch(status: number, body: unknown) {
  const fn = vi.fn().mockResolvedValue({
    ok: status >= 200 && status < 300,
    status,
    text: async () => (body === undefined ? '' : JSON.stringify(body)),
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

describe('api client', () => {
  it('returns data from the envelope and appends query params', async () => {
    const fetchMock = mockFetch(200, { code: 0, message: 'ok', data: { items: [1] } })
    const data = await request('/admin/orders', { query: { status: 'PAID', limit: 20, keyword: '' } })
    expect(data).toEqual({ items: [1] })
    const url = fetchMock.mock.calls[0][0] as string
    expect(url).toBe('/api/v1/admin/orders?status=PAID&limit=20')
  })

  it('does not double-prefix when caller already uses /api/', async () => {
    const fetchMock = mockFetch(200, { code: 0, data: null })
    await request('/api/v1/admin/dashboard')
    expect(fetchMock.mock.calls[0][0]).toBe('/api/v1/admin/dashboard')
  })

  it('sends bearer token when logged in', async () => {
    setToken('token-1')
    expect(getToken()).toBe('token-1')
    const fetchMock = mockFetch(200, { code: 0, data: null })
    await request('/me')
    const init = fetchMock.mock.calls[0][1] as RequestInit
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer token-1')
  })

  it('throws ApiError with the backend message and status', async () => {
    mockFetch(422, { code: 422, message: '退款金额超过可退金额' })
    await expect(request('/admin/orders/x/refunds', { method: 'POST', body: {} })).rejects.toMatchObject({
      message: '退款金额超过可退金额',
      status: 422,
    })
  })

  it('clears session and emits an event on 401', async () => {
    setToken('expired')
    mockFetch(401, { code: 401, message: '未登录或会话已失效' })
    const listener = vi.fn()
    window.addEventListener('admin:unauthorized', listener)
    await expect(request('/admin/orders')).rejects.toBeInstanceOf(ApiError)
    expect(getToken()).toBe('')
    expect(listener).toHaveBeenCalled()
    window.removeEventListener('admin:unauthorized', listener)
  })

  it('reports network failures without leaking a stack', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')))
    await expect(request('/admin/orders')).rejects.toThrow('网络连接失败')
  })
})
