import ElementPlus from 'element-plus'
import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { adminApi } from '@/api/admin'
import { auth } from '@/stores/auth'
import PackagesView from '@/views/PackagesView.vue'

const PACKAGES = [
  {
    id: 'pkg_normal',
    code: 'normal',
    name: '普通门诊陪诊',
    status: 'active',
    versions: [
      {
        id: 'v1',
        version: 1,
        priceCents: 19900,
        status: 'ACTIVE',
        effectiveFrom: '2026-12-01T00:00:00Z',
        effectiveTo: null,
        content: [],
      },
      {
        id: 'v0',
        version: 0,
        priceCents: 17900,
        status: 'SUPERSEDED',
        effectiveFrom: '2026-11-01T00:00:00Z',
        effectiveTo: '2026-12-01T00:00:00Z',
        content: [],
      },
    ],
  },
]

const RULES = [
  {
    id: 'rule_1',
    rateBp: 1200,
    rateText: '12.00%',
    status: 'ACTIVE',
    effectiveFrom: '2026-12-01T00:00:00Z',
    effectiveTo: null,
  },
]

function mountView() {
  return mount(PackagesView, { global: { plugins: [ElementPlus] } })
}

describe('packages page', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
    vi.spyOn(adminApi, 'packages').mockResolvedValue(PACKAGES as never)
    vi.spyOn(adminApi, 'commissionRules').mockResolvedValue(RULES as never)
  })

  it('renders current price and keeps history visible', async () => {
    auth.state.me = { id: 'u1', name: '运营', role: 'user', staffRole: 'operator' }
    const wrapper = mountView()
    await flushPromises()
    const text = wrapper.text()
    expect(text).toContain('普通门诊陪诊')
    expect(text).toContain('¥199.00')
    expect(text).toContain('当前生效')
    expect(text).toContain('新增价格版本')
  })

  it('hides price editing from finance but keeps commission editing', async () => {
    auth.state.me = { id: 'u2', name: '财务', role: 'user', staffRole: 'finance' }
    const wrapper = mountView()
    await flushPromises()
    const text = wrapper.text()
    expect(text).not.toContain('新增价格版本')
    expect(text).toContain('新增抽成版本')
  })

  it('shows the backend error instead of fake prices', async () => {
    vi.spyOn(adminApi, 'packages').mockRejectedValue(new Error('套餐价格尚未配置'))
    auth.state.me = { id: 'u3', name: '运营', role: 'user', staffRole: 'operator' }
    const wrapper = mountView()
    await flushPromises()
    expect(wrapper.text()).toContain('套餐价格尚未配置')
  })
})
