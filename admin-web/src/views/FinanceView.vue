<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">财务管理</h2>
        <p class="page-subtitle">支付、退款与陪诊师结算流水；金额均为整数分。</p>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <el-tabs v-model="tab" @tab-change="load">
      <el-tab-pane label="支付记录" name="payments">
        <el-table :data="payments" v-loading="loading" border>
          <el-table-column prop="orderId" label="订单号" width="190">
            <template #default="{ row }">
              <el-button link type="primary" @click="openOrder(row.orderId)">{{ row.orderId }}</el-button>
            </template>
          </el-table-column>
          <el-table-column prop="paymentType" label="类型" width="130" />
          <el-table-column label="金额" width="110" align="right">
            <template #default="{ row }"><span class="money">{{ money(row.amountCents) }}</span></template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="130" />
          <el-table-column prop="channel" label="渠道" width="100" />
          <el-table-column label="支付时间" width="160">
            <template #default="{ row }">{{ formatTime(row.paidAt) }}</template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="退款记录" name="refunds">
        <div class="filters">
          <el-input v-model="orderId" placeholder="按订单号筛选" clearable style="width: 240px" @keyup.enter="load" />
          <el-button @click="load">筛选</el-button>
        </div>
        <el-table :data="refunds" v-loading="loading" border>
          <el-table-column prop="orderId" label="订单号" width="190">
            <template #default="{ row }">
              <el-button link type="primary" @click="openOrder(row.orderId)">{{ row.orderId }}</el-button>
            </template>
          </el-table-column>
          <el-table-column label="退款金额" width="110" align="right">
            <template #default="{ row }"><span class="money">{{ money(row.amountCents) }}</span></template>
          </el-table-column>
          <el-table-column prop="reason" label="原因" min-width="200" />
          <el-table-column prop="status" label="状态" width="130" />
          <el-table-column label="时间" width="160">
            <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="结算记录" name="settlements">
        <div class="filters">
          <el-select v-model="settlementStatus" placeholder="结算状态" clearable style="width: 150px" @change="load">
            <el-option label="待结算" value="INITIATED" />
            <el-option label="已结算" value="SETTLED" />
            <el-option label="已取消" value="CANCELLED" />
          </el-select>
        </div>
        <el-table :data="settlements" v-loading="loading" border>
          <el-table-column prop="orderId" label="订单号" width="190">
            <template #default="{ row }">
              <el-button link type="primary" @click="openOrder(row.orderId)">{{ row.orderId }}</el-button>
            </template>
          </el-table-column>
          <el-table-column prop="providerId" label="陪诊师" width="130" />
          <el-table-column label="订单实收" width="110" align="right">
            <template #default="{ row }"><span class="money">{{ money(row.grossCents) }}</span></template>
          </el-table-column>
          <el-table-column label="平台抽成" width="110" align="right">
            <template #default="{ row }"><span class="money">{{ money(row.commissionCents) }}</span></template>
          </el-table-column>
          <el-table-column label="应结金额" width="110" align="right">
            <template #default="{ row }"><span class="money">{{ money(row.netCents) }}</span></template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="120" />
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button link type="success" @click="changeStatus(row.id, 'SETTLED')">确认结算</el-button>
              <el-button link type="danger" @click="changeStatus(row.id, 'CANCELLED')">取消</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'

import { adminApi, type Payment, type Refund, type Settlement } from '@/api/admin'
import { formatTime, money } from '@/utils/format'

const router = useRouter()
const tab = ref('payments')
const payments = ref<Payment[]>([])
const refunds = ref<Refund[]>([])
const settlements = ref<Settlement[]>([])
const orderId = ref('')
const settlementStatus = ref('')
const loading = ref(false)

async function load() {
  loading.value = true
  try {
    if (tab.value === 'payments') {
      payments.value = (await adminApi.payments({ limit: 100, offset: 0 })).items
    } else if (tab.value === 'refunds') {
      refunds.value = (await adminApi.refunds({ orderId: orderId.value, limit: 100, offset: 0 })).items
    } else {
      settlements.value = await adminApi.settlements({ status: settlementStatus.value, limit: 200 })
    }
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '加载失败')
  } finally {
    loading.value = false
  }
}

async function changeStatus(id: string, status: 'SETTLED' | 'CANCELLED') {
  try {
    await ElMessageBox.confirm(
      status === 'SETTLED' ? '确认该笔结算已完成打款？' : '取消该笔结算？',
      '结算状态确认',
      { type: 'warning' },
    )
    await adminApi.settlementStatus(id, status)
    ElMessage.success('已更新')
    await load()
  } catch (err) {
    if (err instanceof Error) ElMessage.error(err.message)
  }
}

function openOrder(id: string) {
  router.push(`/orders/${id}`)
}

onMounted(load)
</script>
