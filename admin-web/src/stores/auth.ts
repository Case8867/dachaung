import { computed, reactive } from 'vue'

import { adminApi, type Me } from '@/api/admin'
import { clearSession, getCachedRole, getToken, setCachedRole, setToken } from '@/api/client'

interface AuthState {
  token: string
  me: Me | null
  loading: boolean
}

const state = reactive<AuthState>({
  token: getToken(),
  me: null,
  loading: false,
})

export const staffRole = computed(() => state.me?.staffRole || getCachedRole())

export const auth = {
  state,
  staffRole,

  get isLoggedIn(): boolean {
    return Boolean(state.token)
  },

  /** 前端只做菜单与路由提示，真正的权限在后端 require_staff 校验。 */
  can(roles: string[]): boolean {
    if (!roles.length) return true
    return roles.includes(staffRole.value)
  },

  async login(phone: string, password: string): Promise<Me> {
    const result = await adminApi.login(phone, password)
    setToken(result.token)
    state.token = result.token
    const me = await adminApi.me()
    if (!me.staffRole) {
      clearSession()
      state.token = ''
      state.me = null
      throw new Error('该账号不是平台员工，无法登录管理后台')
    }
    state.me = me
    setCachedRole(me.staffRole)
    return me
  },

  async restore(): Promise<void> {
    if (!state.token || state.me) return
    state.loading = true
    try {
      const me = await adminApi.me()
      if (!me.staffRole) {
        clearSession()
        state.token = ''
        return
      }
      state.me = me
      setCachedRole(me.staffRole)
    } catch {
      clearSession()
      state.token = ''
      state.me = null
    } finally {
      state.loading = false
    }
  },

  logout(): void {
    clearSession()
    state.token = ''
    state.me = null
    setCachedRole('')
  },
}
