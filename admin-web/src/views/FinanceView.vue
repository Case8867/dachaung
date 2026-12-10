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
          <el-table-column prop="status" label="账本状态" width="110" />
          <el-table-column label="出款" width="120">
            <template #default="{ row }">
              <el-tag :type="row.payoutStatus === 'PAID' ? 'success' : 'warning'" size="small">
                {{ row.payoutStatus === 'PAID' ? '已出款' : '未出款' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="payoutRef" label="出款凭证" width="170" />
          <el-table-column label="操作" width="220" fixed="right">
            <template #default="{ row }">
              <el-button
                v-if="row.payoutStatus !== 'PAID'"
                link
                type="primary"
                @click="openPayout(row)"
              >
                登记出款
              </el-button>
              <el-tooltip
                :disabled="row.payoutStatus === 'PAID'"
                content="必须先登记实际出款凭证，才能标记已结算"
              >
                <span>
                  <el-button
                    link
                    type="success"
                    :disabled="!canMarkSettled(row)"
                    @click="changeStatus(row.id, 'SETTLED')"
                  >
                    确认结算
                  </el-button>
                </span>
              </el-tooltip>
              <el-button
                link
                type="danger"
                :disabled="row.payoutStatus === 'PAID'"
                @click="changeStatus(row.id, 'CANCELLED')"
              >
                取消
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="退款追偿" name="recoveries">
        <el-alert
          type="warning"
          :closable="false"
          show-icon
          title="出款后发生退款时的应追回金额；原出款记录不会被改写。追偿完成需人工登记。"
          style="margin-bottom: 12px"
        />
        <el-table :data="recoveries" v-loading="loading" border>
          <el-table-column prop="orderId" label="订单号" width="190">
            <template #default="{ row }">
              <el-button link type="primary" @click="openOrder(row.orderId)">{{ row.orderId }}</el-button>
            </template>
          </el-table-column>
          <el-table-column prop="providerId" label="陪诊师" width="130" />
          <el-table-column label="应追回" width="120" align="right">
            <template #default="{ row }">{{ money(row.amountCents) }}</template>
          </el-table-column>
          <el-table-column label="状态" width="120">
            <template #default="{ row }">
              <el-tag :type="row.status === 'RECOVERED' ? 'success' : 'warning'" size="small">
                {{ row.status === 'RECOVERED' ? '已追偿' : '待追偿' }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="note" label="备注" min-width="160" />
          <el-table-column label="追偿时间" width="160">
            <template #default="{ row }">{{ row.recoveredAt ? formatTime(row.recoveredAt) : '—' }}</template>
          </el-table-column>
          <el-table-column label="操作" width="130" fixed="right">
            <template #default="{ row }">
              <el-button
                v-if="row.status !== 'RECOVERED'"
                link
                type="primary"
                @click="recover(row)"
              >
                标记已追偿
              </el-button>
              <span v-else class="muted">已处理</span>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="payoutVisible" title="登记实际出款" width="440px">
      <el-form label-width="96px">
        <el-form-item label="订单号">
          <el-input :model-value="payoutForm.orderId" disabled />
        </el-form-item>
        <el-form-item label="应结金额">
          <el-input :model-value="money(payoutForm.netCents)" disabled />
        </el-form-item>
        <el-form-item label="出款凭证号">
          <el-input v-model="payoutForm.payoutRef" placeholder="银行流水号 / 转账单号，至少 4 位" />
        </el-form-item>
        <el-form-item label="出款渠道">
          <el-select v-model="payoutForm.payoutChannel" style="width: 100%">
            <el-option label="线下转账" value="offline" />
            <el-option label="网银" value="bank" />
            <el-option label="其他" value="other" />
          </el-select>
        </el-form-item>
        <el-form-item label="备注">
          <el-input v-model="payoutForm.note" type="textarea" :rows="2" placeholder="写入审计日志" />
        </el-form-item>
        <el-alert
          type="info"
          :closable="false"
          title="登记的是线下/网银实际打款凭证，不等于微信自动到账；争议订单会被后端拒绝。"
        />
      </el-form>
      <template #footer>
        <el-button @click="payoutVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitPayout">确认登记</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useRouter } from 'vue-router'

import { adminApi, type Payment, type Recovery, type Refund, type Settlement } from '@/api/admin'
import { formatTime, money } from '@/utils/format'
import { canMarkSettled } from '@/utils/settlement'

const router = useRouter()
const tab = ref('payments')
const payments = ref<Payment[]>([])
const refunds = ref<Refund[]>([])
const settlements = ref<Settlement[]>([])
const recoveries = ref<Recovery[]>([])
const orderId = ref('')
const settlementStatus = ref('')
const loading = ref(false)
const submitting = ref(false)
const payoutVisible = ref(false)
const payoutForm = reactive({
  id: '',
  orderId: '',
  netCents: 0,
  payoutRef: '',
  payoutChannel: 'offline',
  note: '',
})

async function load() {
  loading.value = true
  try {
    if (tab.value === 'payments') {
      payments.value = (await adminApi.payments({ limit: 100, offset: 0 })).items
    } else if (tab.value === 'refunds') {
      refunds.value = (await adminApi.refunds({ orderId: orderId.value, limit: 100, offset: 0 })).items
    } else if (tab.value === 'settlements') {
      settlements.value = await adminApi.settlements({ status: settlementStatus.value, limit: 200 })
    } else {
      recoveries.value = await adminApi.recoveries({ limit: 200 })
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

async function recover(row: Recovery) {
  try {
    const { value } = await ElMessageBox.prompt('登记追偿完成（备注写入审计日志）', '追偿确认', {
      inputPlaceholder: '如：已从下次结算抵扣',
      inputValidator: (v) => (v && v.trim().length >= 2) || '请填写备注',
      type: 'warning',
    })
    await adminApi.recoverItem(row.id, { note: value.trim() })
    ElMessage.success('已登记追偿')
    await load()
  } catch (err) {
    if (err instanceof Error) ElMessage.error(err.message)
  }
}

function openPayout(row: Settlement) {
  payoutForm.id = row.id
  payoutForm.orderId = row.orderId
  payoutForm.netCents = row.netCents
  payoutForm.payoutRef = ''
  payoutForm.payoutChannel = 'offline'
  payoutForm.note = ''
  payoutVisible.value = true
}

async function submitPayout() {
  if (payoutForm.payoutRef.trim().length < 4) {
    ElMessage.warning('请填写至少 4 位的出款凭证号')
    return
  }
  submitting.value = true
  try {
    await adminApi.settlementPayout(payoutForm.id, {
      payoutRef: payoutForm.payoutRef.trim(),
      payoutChannel: payoutForm.payoutChannel,
      note: payoutForm.note,
    })
    ElMessage.success('出款已登记')
    payoutVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '登记失败')
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.muted {
  color: var(--admin-muted);
  font-size: 13px;
}
</style>
