<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">售后管理</h2>
        <p class="page-subtitle">投诉处理、迟到订单与重新匹配统一在这里跟进。</p>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <el-tabs v-model="tab" @tab-change="load">
      <el-tab-pane label="投诉" name="complaints">
        <div class="filters">
          <el-select v-model="complaintStatus" placeholder="处理状态" clearable style="width: 150px" @change="load">
            <el-option label="待处理" value="PENDING" />
            <el-option label="已处理" value="RESOLVED" />
            <el-option label="已驳回" value="REJECTED" />
          </el-select>
        </div>
        <el-table :data="complaints" v-loading="loading" border>
          <el-table-column prop="orderId" label="订单号" width="190">
            <template #default="{ row }">
              <el-button link type="primary" @click="openOrder(row.orderId)">{{ row.orderId }}</el-button>
            </template>
          </el-table-column>
          <el-table-column prop="complaintType" label="类型" width="110" />
          <el-table-column prop="description" label="说明" min-width="220" />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="statusTagType(row.status)" size="small">{{ row.status === 'PENDING' ? '待处理' : row.status === 'RESOLVED' ? '已处理' : '已驳回' }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="result" label="处理结论" min-width="180" />
          <el-table-column label="提交时间" width="160">
            <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <el-button v-if="row.status === 'PENDING'" link type="primary" @click="openResolve(row)">处理</el-button>
              <span v-else class="muted">已处理</span>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="售后处理中" name="aftersale">
        <el-alert
          type="info"
          :closable="false"
          show-icon
          title="含客服协调（重新匹配超时）与取消申请订单；投诉需在“投诉”页处理。"
          style="margin-bottom: 12px"
        />
        <el-table :data="aftersaleOrders" v-loading="loading" border>
          <el-table-column prop="id" label="订单号" width="190">
            <template #default="{ row }">
              <el-button link type="primary" @click="openOrder(row.id)">{{ row.id }}</el-button>
            </template>
          </el-table-column>
          <el-table-column prop="patientName" label="就诊人" width="100" />
          <el-table-column prop="hospital" label="医院" min-width="150" />
          <el-table-column label="来源" width="130">
            <template #default="{ row }">{{ SOURCE_LABELS[row.source] || row.source || '—' }}</template>
          </el-table-column>
          <el-table-column label="原状态" width="120">
            <template #default="{ row }">{{ ORDER_STATUS_LABELS[row.preStatus] || row.preStatus || '缺失' }}</template>
          </el-table-column>
          <el-table-column label="支付状态" width="130">
            <template #default="{ row }">{{ PAYMENT_STATUS_LABELS[row.paymentStatus] || row.paymentStatus }}</template>
          </el-table-column>
          <el-table-column label="退款/结算" width="150">
            <template #default="{ row }">
              ¥{{ (row.refundCents / 100).toFixed(2) }} / {{ row.settlementStatus || '—' }}
            </template>
          </el-table-column>
          <el-table-column label="操作" width="120" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openAftersale(row)">
                {{ row.hasPendingComplaint ? '去投诉处理' : '处理' }}
              </el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="迟到订单" name="late">
        <el-table :data="lateOrders" v-loading="loading" border>
          <el-table-column prop="id" label="订单号" width="190">
            <template #default="{ row }">
              <el-button link type="primary" @click="openOrder(row.id)">{{ row.id }}</el-button>
            </template>
          </el-table-column>
          <el-table-column prop="patientName" label="就诊人" width="100" />
          <el-table-column prop="hospital" label="医院" min-width="160" />
          <el-table-column label="迟到档位" width="110">
            <template #default="{ row }">第 {{ row.lateStage }} 档</template>
          </el-table-column>
          <el-table-column prop="guideName" label="陪诊师" width="110" />
          <el-table-column label="订单状态" width="120">
            <template #default="{ row }">{{ ORDER_STATUS_LABELS[row.status] || row.status }}</template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="重新匹配" name="rematch">
        <el-table :data="rematches" v-loading="loading" border>
          <el-table-column prop="id" label="订单号" width="190">
            <template #default="{ row }">
              <el-button link type="primary" @click="openOrder(row.id)">{{ row.id }}</el-button>
            </template>
          </el-table-column>
          <el-table-column prop="patientName" label="就诊人" width="100" />
          <el-table-column prop="hospital" label="医院" min-width="160" />
          <el-table-column label="订单状态" width="120">
            <template #default="{ row }">{{ ORDER_STATUS_LABELS[row.status] || row.status }}</template>
          </el-table-column>
          <el-table-column prop="guideName" label="当前陪诊师" width="120" />
          <el-table-column label="操作" width="120">
            <template #default="{ row }">
              <el-button link type="primary" @click="openOrder(row.id)">查看详情</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="resolveVisible" title="处理投诉" width="460px">
      <el-form label-width="90px">
        <el-form-item label="订单号"><el-input :model-value="current?.orderId" disabled /></el-form-item>
        <el-form-item label="投诉说明"><el-input :model-value="current?.description" type="textarea" :rows="2" disabled /></el-form-item>
        <el-form-item label="处理结果">
          <el-radio-group v-model="resolveForm.status">
            <el-radio value="resolved">已解决</el-radio>
            <el-radio value="rejected">驳回</el-radio>
          </el-radio-group>
        </el-form-item>
        <el-form-item label="处理结论">
          <el-input v-model="resolveForm.result" type="textarea" :rows="3" placeholder="至少 5 个字，写入审计日志" />
        </el-form-item>
        <el-form-item label="订单处理">
          <el-select v-model="resolveForm.orderOutcome" style="width: 220px">
            <el-option label="恢复原状态（不成立/继续履约）" value="resume" />
            <el-option label="完成订单" value="complete" />
            <el-option label="取消结案（需先退款）" value="cancel" />
          </el-select>
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="resolveVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitResolve">提交</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="aftersaleVisible" title="处理售后（客服协调/取消申请）" width="460px">
      <el-form label-width="90px">
        <el-form-item label="订单号"><el-input :model-value="currentOrder?.id" disabled /></el-form-item>
        <el-form-item label="来源">
          <el-input :model-value="SOURCE_LABELS[currentOrder?.source || ''] || currentOrder?.source || '—'" disabled />
        </el-form-item>
        <el-form-item label="原状态">
          <el-input :model-value="ORDER_STATUS_LABELS[currentOrder?.preStatus || ''] || currentOrder?.preStatus || '缺失'" disabled />
        </el-form-item>
        <el-form-item label="处理方式">
          <el-select v-model="aftersaleForm.orderOutcome" style="width: 240px">
            <el-option label="恢复原状态（重新匹配）" value="resume" />
            <el-option label="完成订单" value="complete" />
            <el-option label="取消结案（需已退款）" value="cancel" />
          </el-select>
        </el-form-item>
        <el-form-item label="处理结论">
          <el-input v-model="aftersaleForm.result" type="textarea" :rows="3" placeholder="至少 5 个字，写入审计日志" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="aftersaleVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitAftersale">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRouter } from 'vue-router'

import { adminApi, type AftersaleOrder, type Complaint, type OrderSummary } from '@/api/admin'
import {
  ORDER_STATUS_LABELS,
  PAYMENT_STATUS_LABELS,
  formatTime,
  statusTagType,
} from '@/utils/format'

const SOURCE_LABELS: Record<string, string> = {
  complaint: '用户投诉',
  rematch_timeout: '重新匹配超时转客服',
  cancel_request: '用户取消申请',
  cancel_refund_pending: '取消退款未完成',
}

const router = useRouter()
const tab = ref('complaints')
const complaints = ref<Complaint[]>([])
const aftersaleOrders = ref<AftersaleOrder[]>([])
const lateOrders = ref<OrderSummary[]>([])
const rematches = ref<OrderSummary[]>([])
const complaintStatus = ref('PENDING')
const loading = ref(false)
const submitting = ref(false)
const resolveVisible = ref(false)
const aftersaleVisible = ref(false)
const current = ref<Complaint | null>(null)
const currentOrder = ref<AftersaleOrder | null>(null)
const resolveForm = reactive({ status: 'resolved', result: '', orderOutcome: 'resume' })
const aftersaleForm = reactive({ result: '', orderOutcome: 'resume' })

async function load() {
  loading.value = true
  try {
    if (tab.value === 'complaints') {
      complaints.value = await adminApi.complaints({ status: complaintStatus.value, limit: 200 })
    } else if (tab.value === 'aftersale') {
      aftersaleOrders.value = await adminApi.aftersaleOrders(200)
    } else if (tab.value === 'late') {
      lateOrders.value = await adminApi.lateOrders(200)
    } else {
      rematches.value = await adminApi.rematches(200)
    }
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '加载失败')
  } finally {
    loading.value = false
  }
}

function openResolve(row: Complaint) {
  current.value = row
  resolveForm.status = 'resolved'
  resolveForm.result = ''
  resolveForm.orderOutcome = 'resume'
  resolveVisible.value = true
}

function openAftersale(row: AftersaleOrder) {
  if (row.hasPendingComplaint) {
    tab.value = 'complaints'
    complaintStatus.value = 'PENDING'
    void load()
    ElMessage.info('该订单有待处理投诉，请到“投诉”页处理')
    return
  }
  currentOrder.value = row
  aftersaleForm.result = ''
  aftersaleForm.orderOutcome = 'resume'
  aftersaleVisible.value = true
}

async function submitAftersale() {
  if (!currentOrder.value) return
  if (aftersaleForm.result.trim().length < 5) {
    ElMessage.warning('处理结论至少 5 个字')
    return
  }
  submitting.value = true
  try {
    await adminApi.resolveAftersale(currentOrder.value.id, {
      orderOutcome: aftersaleForm.orderOutcome,
      result: aftersaleForm.result.trim(),
    })
    ElMessage.success('已处理')
    aftersaleVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '提交失败')
  } finally {
    submitting.value = false
  }
}

async function submitResolve() {
  if (!current.value) return
  if (resolveForm.result.trim().length < 5) {
    ElMessage.warning('处理结论至少 5 个字')
    return
  }
  submitting.value = true
  try {
    await adminApi.resolveComplaint(current.value.id, {
      status: resolveForm.status,
      result: resolveForm.result.trim(),
      orderOutcome: resolveForm.orderOutcome,
    })
    ElMessage.success('已处理')
    resolveVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '提交失败')
  } finally {
    submitting.value = false
  }
}

function openOrder(id: string) {
  router.push(`/orders/${id}`)
}

onMounted(load)
</script>

<style scoped>
.muted {
  color: var(--admin-muted);
  font-size: 13px;
}
</style>
