<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">订单管理</h2>
        <p class="page-subtitle">仅展示订单与售后必要字段，不包含病历与健康资料。</p>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <div class="filters">
      <el-input v-model="filters.keyword" placeholder="订单号 / 患者 / 医院" clearable style="width: 220px" @keyup.enter="search" />
      <el-select v-model="filters.status" placeholder="订单状态" clearable style="width: 150px">
        <el-option v-for="(label, value) in ORDER_STATUS_LABELS" :key="value" :label="label" :value="value" />
      </el-select>
      <el-date-picker
        v-model="range"
        type="daterange"
        value-format="YYYY-MM-DD"
        start-placeholder="开始日期"
        end-placeholder="结束日期"
        style="width: 260px"
      />
      <el-button type="primary" @click="search">查询</el-button>
    </div>

    <el-alert v-if="error" :title="error" type="error" :closable="false" class="error" />

    <el-table :data="items" v-loading="loading" border @row-click="openOrder" row-class-name="clickable">
      <el-table-column prop="id" label="订单号" width="190" />
      <el-table-column prop="patientName" label="就诊人" width="100" />
      <el-table-column label="医院/科室" min-width="180">
        <template #default="{ row }">{{ row.hospital }}<span class="muted"> · {{ row.department }}</span></template>
      </el-table-column>
      <el-table-column label="就诊时间" width="150">
        <template #default="{ row }">{{ row.visitAt }}</template>
      </el-table-column>
      <el-table-column label="下单时间" width="160">
        <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
      </el-table-column>
      <el-table-column label="状态" width="110">
        <template #default="{ row }">
          <el-tag :type="statusTagType(row.status)" size="small">{{ ORDER_STATUS_LABELS[row.status] || row.status }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="支付" width="110">
        <template #default="{ row }">
          <el-tag :type="statusTagType(row.paymentStatus)" size="small" effect="plain">
            {{ PAYMENT_STATUS_LABELS[row.paymentStatus] || row.paymentStatus }}
          </el-tag>
        </template>
      </el-table-column>
      <el-table-column label="金额" width="100" align="right">
        <template #default="{ row }"><span class="money">{{ money(row.amountCents + (row.upgradeAmountCents || 0)) }}</span></template>
      </el-table-column>
      <el-table-column prop="guideName" label="陪诊师" width="100" />
      <el-table-column label="迟到" width="80">
        <template #default="{ row }">{{ row.lateStage ? `第 ${row.lateStage} 档` : '—' }}</template>
      </el-table-column>
      <el-table-column label="退款" width="100" align="right">
        <template #default="{ row }"><span class="money">{{ money(row.refundCents) }}</span></template>
      </el-table-column>
    </el-table>

    <el-pagination
      class="pager"
      layout="total, prev, pager, next"
      :total="total"
      :page-size="pageSize"
      :current-page="page"
      @current-change="changePage"
    />
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'

import { adminApi, type OrderSummary } from '@/api/admin'
import { ORDER_STATUS_LABELS, PAYMENT_STATUS_LABELS, formatTime, money, statusTagType } from '@/utils/format'

const router = useRouter()
const items = ref<OrderSummary[]>([])
const total = ref(0)
const page = ref(1)
const pageSize = 20
const loading = ref(false)
const error = ref('')
const filters = reactive({ keyword: '', status: '' })
const range = ref<[string, string] | null>(null)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const result = await adminApi.orders({
      keyword: filters.keyword,
      status: filters.status,
      dateFrom: range.value?.[0] || '',
      dateTo: range.value?.[1] || '',
      limit: pageSize,
      offset: (page.value - 1) * pageSize,
    })
    items.value = result.items
    total.value = result.total || 0
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载失败'
  } finally {
    loading.value = false
  }
}

function search() {
  page.value = 1
  load()
}

function changePage(value: number) {
  page.value = value
  load()
}

function openOrder(row: OrderSummary) {
  router.push(`/orders/${row.id}`)
}

onMounted(load)
</script>

<style scoped>
.pager {
  margin-top: 14px;
  justify-content: flex-end;
}

.muted {
  color: var(--admin-muted);
}

.error {
  margin-bottom: 12px;
}

:deep(.clickable) {
  cursor: pointer;
}
</style>
