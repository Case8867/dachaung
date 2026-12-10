<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">工作台</h2>
        <p class="page-subtitle">数据直接来自后端统计，不使用任何模拟值。</p>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" :closable="false" class="error" />
    <el-row :gutter="14" v-loading="loading">
      <el-col v-for="card in cards" :key="card.key" :xs="12" :sm="8" :md="6" class="col">
        <div class="card-block stat" @click="card.to && router.push(card.to)">
          <div class="stat-label">{{ card.label }}</div>
          <div class="stat-value money">{{ data ? data[card.key] : '—' }}</div>
          <div class="stat-hint">{{ card.hint }}</div>
        </div>
      </el-col>
    </el-row>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import { adminApi, type Dashboard } from '@/api/admin'

const router = useRouter()
const data = ref<Dashboard | null>(null)
const loading = ref(false)
const error = ref('')

const cards: Array<{ key: keyof Dashboard; label: string; hint: string; to?: string }> = [
  { key: 'todayOrders', label: '今日订单', hint: '今日新建订单数', to: '/orders' },
  { key: 'waitProvider', label: '待接单', hint: '等待陪诊师接单', to: '/orders' },
  { key: 'waitPayment', label: '待支付', hint: '2 小时内需完成支付', to: '/orders' },
  { key: 'waitService', label: '待服务', hint: '已支付等待到院', to: '/orders' },
  { key: 'inService', label: '服务中', hint: '正在陪诊', to: '/orders' },
  { key: 'pendingConfirm', label: '待确认完成', hint: '等待用户确认', to: '/orders' },
  { key: 'afterSale', label: '售后处理中', hint: '争议或退款待处理', to: '/after-sales' },
  { key: 'pendingComplaints', label: '待处理投诉', hint: '尚未给出结论', to: '/after-sales' },
  { key: 'pendingProviders', label: '待审核陪诊师', hint: '入驻资料待核验', to: '/providers' },
  { key: 'pendingRefunds', label: '待退款', hint: '渠道退款处理中', to: '/finance' },
]

async function load() {
  loading.value = true
  error.value = ''
  try {
    data.value = await adminApi.dashboard()
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载失败'
  } finally {
    loading.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.col {
  margin-bottom: 14px;
}

.stat {
  cursor: pointer;
  transition: box-shadow 0.2s;
}

.stat:hover {
  box-shadow: 0 6px 18px rgba(31, 45, 42, 0.08);
}

.stat-label {
  font-size: 13px;
  color: var(--admin-muted);
}

.stat-value {
  font-size: 28px;
  font-weight: 600;
  margin: 6px 0 2px;
}

.stat-hint {
  font-size: 12px;
  color: var(--admin-muted);
}

.error {
  margin-bottom: 12px;
}
</style>
