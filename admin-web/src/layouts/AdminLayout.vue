<template>
  <el-container class="layout">
    <el-aside width="216px" class="aside">
      <div class="brand">
        <div class="brand-mark">安</div>
        <div>
          <div class="brand-name">安程医伴</div>
          <div class="brand-sub">运营管理后台</div>
        </div>
      </div>
      <el-menu :default-active="activeMenu" router class="menu">
        <el-menu-item v-for="item in menus" :key="item.path" :index="item.path">
          {{ item.title }}
        </el-menu-item>
      </el-menu>
      <div class="aside-footer">
        <div class="role-note">当前岗位：{{ roleLabel }}</div>
        <div class="role-note">权限以后端校验为准</div>
      </div>
    </el-aside>
    <el-container>
      <el-header class="header">
        <div class="header-title">{{ currentTitle }}</div>
        <div class="header-right">
          <span class="muted">{{ auth.state.me?.name || '员工' }}</span>
          <el-tag size="small" type="success">{{ roleLabel }}</el-tag>
          <el-button link type="danger" @click="logout">退出登录</el-button>
        </div>
      </el-header>
      <el-main class="main">
        <router-view />
      </el-main>
    </el-container>
  </el-container>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { auth } from '@/stores/auth'

const route = useRoute()
const router = useRouter()

const ROLE_LABELS: Record<string, string> = {
  admin: '管理员',
  operator: '运营',
  support: '客服',
  finance: '财务',
  auditor: '审计',
}

const MENUS = [
  { path: '/', title: '工作台', roles: [] as string[] },
  { path: '/orders', title: '订单管理', roles: ['admin', 'operator', 'support', 'finance'] },
  { path: '/providers', title: '陪诊师管理', roles: ['admin', 'operator', 'support'] },
  { path: '/directory', title: '医院目录', roles: ['admin', 'operator'] },
  { path: '/packages', title: '套餐与价格', roles: ['admin', 'operator', 'finance'] },
  { path: '/after-sales', title: '售后管理', roles: ['admin', 'operator', 'support'] },
  { path: '/finance', title: '财务管理', roles: ['admin', 'finance'] },
  { path: '/system', title: '系统管理', roles: ['admin', 'auditor'] },
]

const menus = computed(() => MENUS.filter((item) => auth.can(item.roles)))
const roleLabel = computed(() => ROLE_LABELS[auth.staffRole.value] || auth.staffRole.value || '未识别')
const activeMenu = computed(() => (route.path.startsWith('/orders') ? '/orders' : route.path))
const currentTitle = computed(() => (route.meta.title as string) || '工作台')

function logout() {
  auth.logout()
  router.push('/login')
}
</script>

<style scoped>
.layout {
  min-height: 100vh;
}

.aside {
  background: #12332a;
  color: #dcebe5;
  display: flex;
  flex-direction: column;
}

.brand {
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 18px 16px;
}

.brand-mark {
  width: 36px;
  height: 36px;
  border-radius: 8px;
  background: #d7a86e;
  color: #3b2a14;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
}

.brand-name {
  font-size: 15px;
  font-weight: 600;
  color: #fff;
}

.brand-sub {
  font-size: 12px;
  color: #9db8ae;
}

.menu {
  flex: 1;
  border-right: none;
  background: transparent;
  --el-menu-bg-color: transparent;
  --el-menu-text-color: #c7dcd3;
  --el-menu-hover-bg-color: rgba(255, 255, 255, 0.06);
  --el-menu-active-color: #ffffff;
}

.menu :deep(.el-menu-item.is-active) {
  background: rgba(215, 168, 110, 0.18);
  color: #f0d7b3;
}

.aside-footer {
  padding: 14px 16px;
  border-top: 1px solid rgba(255, 255, 255, 0.08);
}

.role-note {
  font-size: 12px;
  color: #93ada4;
  line-height: 1.7;
}

.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  background: #fff;
  border-bottom: 1px solid #e6ecea;
}

.header-title {
  font-size: 15px;
  font-weight: 600;
}

.header-right {
  display: flex;
  align-items: center;
  gap: 10px;
}

.muted {
  color: var(--admin-muted);
  font-size: 13px;
}

.main {
  padding: 20px;
}
</style>
