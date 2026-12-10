import type { RouteLocationNormalized } from 'vue-router'

import { auth } from '@/stores/auth'

const ORDER_ROLES = ['admin', 'operator', 'support', 'finance']

export function routeRoles(meta: RouteLocationNormalized['meta']): string[] {
  return (meta.roles as string[] | undefined) || []
}

/** 路由守卫逻辑单独导出，便于用单元测试覆盖越权跳转。 */
export async function guard(
  to: Pick<RouteLocationNormalized, 'meta' | 'fullPath'>,
): Promise<true | { name: string; query?: Record<string, string> }> {
  if (to.meta.public) return true
  if (!auth.isLoggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  await auth.restore()
  if (!auth.isLoggedIn) {
    return { name: 'login', query: { redirect: to.fullPath } }
  }
  if (!auth.can(routeRoles(to.meta))) {
    return { name: 'forbidden', query: { from: to.fullPath } }
  }
  return true
}

export { ORDER_ROLES }
