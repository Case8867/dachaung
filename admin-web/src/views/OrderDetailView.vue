<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">订单详情</h2>
        <p class="page-subtitle">{{ orderId }}</p>
      </div>
      <div>
        <el-button @click="router.back()">返回</el-button>
        <el-button :loading="loading" @click="load">刷新</el-button>
      </div>
    </div>

    <el-alert v-if="error" :title="error" type="error" :closable="false" class="error" />

    <div v-if="order" v-loading="loading">
      <div class="card-block">
        <h3>订单信息</h3>
        <div class="detail-grid">
          <div class="detail-item">订单状态<strong>{{ ORDER_STATUS_LABELS[order.status] || order.status }}</strong></div>
          <div class="detail-item">支付状态<strong>{{ PAYMENT_STATUS_LABELS[order.paymentStatus] || order.paymentStatus }}</strong></div>
          <div class="detail-item">就诊人<strong>{{ order.patientName }}</strong></div>
          <div class="detail-item">医院<strong>{{ order.hospital }}</strong></div>
          <div class="detail-item">科室<strong>{{ order.department }}</strong></div>
          <div class="detail-item">就诊时间<strong>{{ order.visitAt }}</strong></div>
          <div class="detail-item">订单金额<strong class="money">{{ money(order.amountCents) }}</strong></div>
          <div class="detail-item">升级差价<strong class="money">{{ money(order.upgradeAmountCents) }}</strong></div>
          <div class="detail-item">已退款<strong class="money">{{ money(order.refundCents) }}</strong></div>
          <div class="detail-item">结算状态<strong>{{ order.settlementStatus || '—' }}</strong></div>
          <div class="detail-item">当前陪诊师<strong>{{ order.guideName || '—' }}</strong></div>
          <div class="detail-item">迟到档位<strong>{{ order.lateStage ? `第 ${order.lateStage} 档` : '无' }}</strong></div>
          <div class="detail-item">下单时间<strong>{{ formatTime(order.createdAt) }}</strong></div>
          <div class="detail-item">接单时间<strong>{{ formatTime(order.acceptAt) }}</strong></div>
        </div>
      </div>

      <div class="card-block">
        <h3>操作</h3>
        <div class="actions">
          <el-button v-if="canRefund" type="danger" plain @click="refundVisible = true">人工退款</el-button>
          <el-button v-if="canReplace" type="primary" plain @click="openReplacement">更换陪诊师</el-button>
          <span class="empty-hint" v-if="!canRefund && !canReplace">当前岗位无写操作权限</span>
        </div>
      </div>

      <div class="card-block">
        <h3>履约时间轴</h3>
        <el-timeline v-if="order.events.length">
          <el-timeline-item v-for="event in order.events" :key="event.id" :timestamp="formatTime(event.at)">
            {{ event.title }}<span class="muted" v-if="event.by"> · {{ event.by }}</span>
            <div v-if="event.abnormalReason" class="muted">异常原因：{{ event.abnormalReason }}</div>
          </el-timeline-item>
        </el-timeline>
        <div v-else class="empty-hint">暂无履约事件</div>
      </div>

      <div class="card-block">
        <h3>人员变更记录</h3>
        <el-table :data="order.assignments" size="small" border>
          <el-table-column prop="providerId" label="陪诊师" width="140" />
          <el-table-column prop="type" label="类型" width="120" />
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column label="接单时间" width="150">
            <template #default="{ row }">{{ formatTime(row.acceptedAt) }}</template>
          </el-table-column>
          <el-table-column label="释放时间" width="150">
            <template #default="{ row }">{{ formatTime(row.releasedAt) }}</template>
          </el-table-column>
          <el-table-column prop="changeReason" label="变更原因" min-width="160" />
        </el-table>
        <div class="sub-title">更换申请</div>
        <el-table :data="order.replacementRequests" size="small" border>
          <el-table-column prop="id" label="申请号" width="190" />
          <el-table-column prop="toProviderId" label="目标陪诊师" width="140" />
          <el-table-column prop="status" label="状态" width="180" />
          <el-table-column prop="reason" label="原因" min-width="160" />
          <el-table-column label="发起时间" width="150">
            <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
          </el-table-column>
        </el-table>
      </div>

      <div class="card-block">
        <h3>支付与退款</h3>
        <el-table :data="order.payments" size="small" border>
          <el-table-column prop="id" label="支付单号" width="180" />
          <el-table-column prop="type" label="类型" width="120" />
          <el-table-column label="金额" width="110" align="right">
            <template #default="{ row }"><span class="money">{{ money(row.amountCents) }}</span></template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="110" />
          <el-table-column label="支付时间" width="160">
            <template #default="{ row }">{{ formatTime(row.paidAt) }}</template>
          </el-table-column>
        </el-table>
        <el-table :data="order.refunds" size="small" border class="sub-table">
          <el-table-column prop="paymentId" label="对应支付单" width="180" />
          <el-table-column label="退款金额" width="110" align="right">
            <template #default="{ row }"><span class="money">{{ money(row.amountCents) }}</span></template>
          </el-table-column>
          <el-table-column prop="reason" label="原因" min-width="160" />
          <el-table-column prop="status" label="状态" width="120" />
          <el-table-column label="时间" width="160">
            <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
          </el-table-column>
        </el-table>
      </div>

      <div class="card-block">
        <h3>投诉</h3>
        <el-table :data="order.complaints" size="small" border>
          <el-table-column prop="type" label="类型" width="120" />
          <el-table-column prop="description" label="说明" min-width="200" />
          <el-table-column prop="status" label="状态" width="110" />
          <el-table-column label="时间" width="160">
            <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
          </el-table-column>
        </el-table>
        <div v-if="!order.complaints.length" class="empty-hint">暂无投诉</div>
      </div>
    </div>

    <el-dialog v-model="refundVisible" title="人工退款" width="440px">
      <el-form label-width="90px">
        <el-form-item label="退款金额">
          <el-input v-model="refundForm.amountYuan" placeholder="单位：元，例如 50.00" />
        </el-form-item>
        <el-form-item label="退款原因">
          <el-input v-model="refundForm.reason" type="textarea" :rows="3" placeholder="至少 5 个字，将写入审计日志" />
        </el-form-item>
        <el-alert type="info" :closable="false" title="退款只走原支付渠道，金额不得超过已收减已退。" />
      </el-form>
      <template #footer>
        <el-button @click="refundVisible = false">取消</el-button>
        <el-button type="danger" :loading="submitting" @click="submitRefund">确认退款</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="replacementVisible" title="发起更换陪诊师（需用户确认）" width="480px">
      <el-form label-width="100px">
        <el-form-item label="新陪诊师">
          <el-select v-model="replacementForm.toProviderId" placeholder="选择已通过审核的陪诊师" style="width: 100%">
            <el-option v-for="item in providers" :key="item.id" :label="`${item.name}（${item.city}）`" :value="item.id" />
          </el-select>
        </el-form-item>
        <el-form-item label="更换原因">
          <el-input v-model="replacementForm.reason" type="textarea" :rows="3" placeholder="至少 5 个字" />
        </el-form-item>
        <el-alert type="warning" :closable="false" title="提交后订单编号不变，需患者在小程序确认后才真正更换。" />
      </el-form>
      <template #footer>
        <el-button @click="replacementVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitReplacement">提交申请</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'

import { adminApi, type OrderDetail, type Provider } from '@/api/admin'
import { auth } from '@/stores/auth'
import {
  ORDER_STATUS_LABELS,
  PAYMENT_STATUS_LABELS,
  formatTime,
  money,
  parseYuanToCents,
} from '@/utils/format'

const route = useRoute()
const router = useRouter()
const orderId = String(route.params.id)
const order = ref<OrderDetail | null>(null)
const providers = ref<Provider[]>([])
const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const refundVisible = ref(false)
const replacementVisible = ref(false)
const refundForm = reactive({ amountYuan: '', reason: '' })
const replacementForm = reactive({ toProviderId: '', reason: '' })

const canRefund = computed(() => auth.can(['admin', 'finance', 'support']))
const canReplace = computed(() => auth.can(['admin', 'operator', 'support']))

async function load() {
  loading.value = true
  error.value = ''
  try {
    order.value = await adminApi.orderDetail(orderId)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载失败'
  } finally {
    loading.value = false
  }
}

async function openReplacement() {
  replacementForm.toProviderId = ''
  replacementForm.reason = ''
  try {
    providers.value = await adminApi.providers({ status: 'approved', limit: 200 })
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '陪诊师列表加载失败')
    return
  }
  replacementVisible.value = true
}

async function submitReplacement() {
  if (!replacementForm.toProviderId) {
    ElMessage.warning('请选择新的陪诊师')
    return
  }
  if (replacementForm.reason.trim().length < 5) {
    ElMessage.warning('更换原因至少 5 个字')
    return
  }
  submitting.value = true
  try {
    await adminApi.proposeReplacement(orderId, {
      toProviderId: replacementForm.toProviderId,
      reason: replacementForm.reason.trim(),
    })
    ElMessage.success('已提交，等待用户确认')
    replacementVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '提交失败')
  } finally {
    submitting.value = false
  }
}

async function submitRefund() {
  const amountCents = parseYuanToCents(refundForm.amountYuan)
  if (!amountCents) {
    ElMessage.warning('请输入大于 0 的退款金额')
    return
  }
  if (refundForm.reason.trim().length < 5) {
    ElMessage.warning('退款原因至少 5 个字')
    return
  }
  submitting.value = true
  try {
    await adminApi.refund(orderId, { amountCents, reason: refundForm.reason.trim() })
    ElMessage.success('退款已提交')
    refundVisible.value = false
    refundForm.amountYuan = ''
    refundForm.reason = ''
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '退款失败')
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>

<style scoped>
.actions {
  display: flex;
  gap: 10px;
  align-items: center;
}

.sub-title {
  margin: 14px 0 8px;
  font-size: 13px;
  color: var(--admin-muted);
}

.sub-table {
  margin-top: 10px;
}

.muted {
  color: var(--admin-muted);
}

.error {
  margin-bottom: 12px;
}
</style>
