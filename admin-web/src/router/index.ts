import { createRouter, createWebHistory, type RouteRecordRaw } from 'vue-router'

import { guard } from '@/router/guard'

const ORDER_ROLES = ['admin', 'operator', 'support', 'finance']
const AFTER_SALE_ROLES = ['admin', 'operator', 'support']
const PROVIDER_ROLES = ['admin', 'operator', 'support']
const DIRECTORY_ROLES = ['admin', 'operator']
const PACKAGE_ROLES = ['admin', 'operator', 'finance']
const FINANCE_ROLES = ['admin', 'finance']
const SYSTEM_ROLES = ['admin', 'auditor']

export const routes: RouteRecordRaw[] = [
  {
    path: '/login',
    name: 'login',
    component: () => import('@/views/LoginView.vue'),
    meta: { public: true, title: '登录' },
  },
  {
    path: '/',
    component: () => import('@/layouts/AdminLayout.vue'),
    children: [
      {
        path: '',
        name: 'dashboard',
        component: () => import('@/views/DashboardView.vue'),
        meta: { title: '工作台', roles: [] },
      },
      {
        path: 'orders',
        name: 'orders',
        component: () => import('@/views/OrdersView.vue'),
        meta: { title: '订单管理', roles: ORDER_ROLES },
      },
      {
        path: 'orders/:id',
        name: 'order-detail',
        component: () => import('@/views/OrderDetailView.vue'),
        meta: { title: '订单详情', roles: ORDER_ROLES },
      },
      {
        path: 'providers',
        name: 'providers',
        component: () => import('@/views/ProvidersView.vue'),
        meta: { title: '陪诊师管理', roles: PROVIDER_ROLES },
      },
      {
        path: 'directory',
        name: 'directory',
        component: () => import('@/views/DirectoryView.vue'),
        meta: { title: '医院目录', roles: DIRECTORY_ROLES },
      },
      {
        path: 'packages',
        name: 'packages',
        component: () => import('@/views/PackagesView.vue'),
        meta: { title: '套餐与价格', roles: PACKAGE_ROLES },
      },
      {
        path: 'after-sales',
        name: 'after-sales',
        component: () => import('@/views/AfterSalesView.vue'),
        meta: { title: '售后管理', roles: AFTER_SALE_ROLES },
      },
      {
        path: 'finance',
        name: 'finance',
        component: () => import('@/views/FinanceView.vue'),
        meta: { title: '财务管理', roles: FINANCE_ROLES },
      },
      {
        path: 'system',
        name: 'system',
        component: () => import('@/views/SystemView.vue'),
        meta: { title: '系统管理', roles: SYSTEM_ROLES },
      },
      {
        path: 'forbidden',
        name: 'forbidden',
        component: () => import('@/views/ForbiddenView.vue'),
        meta: { title: '无权访问' },
      },
    ],
  },
  { path: '/:pathMatch(.*)*', redirect: '/' },
]

export function createAdminRouter() {
  const router = createRouter({
    history: createWebHistory(),
    routes,
  })

  router.beforeEach((to) => guard(to))

  return router
}
