<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">陪诊师管理</h2>
        <p class="page-subtitle">入驻审核、资质、培训与违规记录都在这里维护。</p>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <div class="filters">
      <el-select v-model="status" placeholder="审核状态" clearable style="width: 150px" @change="load">
        <el-option label="待审核" value="pending" />
        <el-option label="已通过" value="approved" />
        <el-option label="已驳回" value="rejected" />
      </el-select>
      <el-input v-model="keyword" placeholder="姓名 / 城市" clearable style="width: 200px" @keyup.enter="load" />
      <el-button type="primary" @click="load">查询</el-button>
    </div>

    <el-alert v-if="error" :title="error" type="error" :closable="false" class="error" />

    <el-table :data="items" v-loading="loading" border>
      <el-table-column prop="name" label="姓名" width="110" />
      <el-table-column prop="phone" label="手机号" width="130" />
      <el-table-column prop="city" label="服务城市" width="110" />
      <el-table-column prop="area" label="服务区域" min-width="140" />
      <el-table-column label="审核" width="100">
        <template #default="{ row }">
          <el-tag :type="statusTagType(row.reviewStatus)" size="small">{{ REVIEW_STATUS_LABELS[row.reviewStatus] || row.reviewStatus }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="接单状态" width="100">
        <template #default="{ row }">
          <el-tag :type="statusTagType(row.serviceStatus)" size="small" effect="plain">{{ SERVICE_STATUS_LABELS[row.serviceStatus] || row.serviceStatus }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="订单/完成" width="100">
        <template #default="{ row }">{{ row.orderCount }} / {{ row.completedCount }}</template>
      </el-table-column>
      <el-table-column label="操作" width="200" fixed="right">
        <template #default="{ row }">
          <el-button link type="primary" @click="openDetail(row.id)">详情</el-button>
          <el-button v-if="canManage" link type="primary" @click="openReview(row)">审核</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-drawer v-model="drawerVisible" :title="detail?.name || '陪诊师详情'" size="560px">
      <div v-if="detail" v-loading="detailLoading">
        <div class="detail-grid">
          <div class="detail-item">手机号<strong>{{ detail.phone }}</strong></div>
          <div class="detail-item">服务城市<strong>{{ detail.city }}</strong></div>
          <div class="detail-item">服务区域<strong>{{ detail.area || '—' }}</strong></div>
          <div class="detail-item">接单状态<strong>{{ SERVICE_STATUS_LABELS[detail.serviceStatus] || detail.serviceStatus }}</strong></div>
          <div class="detail-item">完成订单<strong>{{ detail.completedCount }}</strong></div>
          <div class="detail-item">可服务医院<strong>{{ detail.hospitalIds.join('、') || '—' }}</strong></div>
        </div>

        <div class="section-head">资质<tspan /></div>
        <el-table :data="detail.credentials" size="small" border>
          <el-table-column prop="credentialType" label="类型" width="100" />
          <el-table-column prop="credentialNo" label="编号" width="130" />
          <el-table-column prop="status" label="状态" width="100" />
          <el-table-column label="操作" width="150">
            <template #default="{ row }">
              <el-button link type="success" @click="reviewCredential(row.id, 'APPROVED')">通过</el-button>
              <el-button link type="danger" @click="reviewCredential(row.id, 'REJECTED')">驳回</el-button>
            </template>
          </el-table-column>
        </el-table>
        <el-button v-if="canManage" link type="primary" class="add-link" @click="credentialVisible = true">+ 录入资质</el-button>

        <div class="section-head">培训记录</div>
        <el-table :data="detail.trainings" size="small" border>
          <el-table-column prop="course" label="课程" min-width="140" />
          <el-table-column prop="examResult" label="考核" width="90" />
          <el-table-column prop="completedAt" label="完成日期" width="120" />
        </el-table>
        <el-button v-if="canManage" link type="primary" class="add-link" @click="trainingVisible = true">+ 录入培训</el-button>

        <div class="section-head">违规记录</div>
        <el-table :data="detail.violations" size="small" border>
          <el-table-column prop="violationType" label="类型" width="100" />
          <el-table-column prop="description" label="说明" min-width="160" />
          <el-table-column prop="penalty" label="处理" width="120" />
        </el-table>
        <el-button v-if="canManage" link type="danger" class="add-link" @click="violationVisible = true">+ 记录违规</el-button>
      </div>
    </el-drawer>

    <el-dialog v-model="reviewVisible" title="陪诊师审核" width="480px">
      <el-form label-width="96px">
        <el-form-item label="审核结果">
          <el-radio-group v-model="reviewForm.reviewStatus">
            <el-radio value="approved">通过</el-radio>
            <el-radio value="rejected">驳回</el-radio>
            <el-radio value="pending">退回待审</el-radio>
          </el-radio-group>
        </el-form-item>
        <template v-if="reviewForm.reviewStatus === 'approved'">
          <el-form-item label="服务城市">
            <el-input v-model="reviewForm.city" placeholder="例如 北京市" />
          </el-form-item>
          <el-form-item label="可服务医院">
            <el-select v-model="reviewForm.hospitalIds" multiple filterable placeholder="选择医院" style="width: 100%">
              <el-option v-for="item in hospitals" :key="item.id" :label="item.name" :value="item.id" />
            </el-select>
          </el-form-item>
        </template>
        <el-form-item label="审核说明">
          <el-input v-model="reviewForm.reason" type="textarea" :rows="2" placeholder="写入审计日志" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="reviewVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="submitReview">提交</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="credentialVisible" title="录入资质" width="420px">
      <el-form label-width="90px">
        <el-form-item label="资质类型"><el-input v-model="credentialForm.credentialType" placeholder="健康证 / 培训证" /></el-form-item>
        <el-form-item label="证件编号"><el-input v-model="credentialForm.credentialNo" /></el-form-item>
        <el-form-item label="有效期至"><el-input v-model="credentialForm.expiresAt" placeholder="YYYY-MM-DD" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="credentialVisible = false">取消</el-button>
        <el-button type="primary" @click="submitCredential">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="trainingVisible" title="录入培训" width="420px">
      <el-form label-width="90px">
        <el-form-item label="课程"><el-input v-model="trainingForm.course" /></el-form-item>
        <el-form-item label="考核结果"><el-input v-model="trainingForm.examResult" placeholder="PASS / FAIL" /></el-form-item>
        <el-form-item label="完成日期"><el-input v-model="trainingForm.completedAt" placeholder="YYYY-MM-DD" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="trainingVisible = false">取消</el-button>
        <el-button type="primary" @click="submitTraining">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="violationVisible" title="记录违规" width="440px">
      <el-form label-width="90px">
        <el-form-item label="违规类型"><el-input v-model="violationForm.violationType" placeholder="迟到 / 服务态度" /></el-form-item>
        <el-form-item label="关联订单"><el-input v-model="violationForm.orderId" placeholder="可选" /></el-form-item>
        <el-form-item label="情况说明"><el-input v-model="violationForm.description" type="textarea" :rows="3" placeholder="至少 5 个字" /></el-form-item>
        <el-form-item label="处理措施"><el-input v-model="violationForm.penalty" placeholder="警告 / 暂停接单" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="violationVisible = false">取消</el-button>
        <el-button type="danger" @click="submitViolation">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { adminApi, type Hospital, type Provider, type ProviderDetail } from '@/api/admin'
import { auth } from '@/stores/auth'
import {
  REVIEW_STATUS_LABELS,
  SERVICE_STATUS_LABELS,
  statusTagType,
} from '@/utils/format'

const items = ref<Provider[]>([])
const hospitals = ref<Hospital[]>([])
const detail = ref<ProviderDetail | null>(null)
const status = ref('')
const keyword = ref('')
const loading = ref(false)
const detailLoading = ref(false)
const submitting = ref(false)
const error = ref('')
const drawerVisible = ref(false)
const reviewVisible = ref(false)
const credentialVisible = ref(false)
const trainingVisible = ref(false)
const violationVisible = ref(false)

const canManage = computed(() => auth.can(['admin', 'operator']))
const reviewing = ref<Provider | null>(null)
const reviewForm = reactive({ reviewStatus: 'approved', city: '', hospitalIds: [] as string[], reason: '' })
const credentialForm = reactive({ credentialType: '', credentialNo: '', expiresAt: '' })
const trainingForm = reactive({ course: '', examResult: 'PASS', completedAt: '' })
const violationForm = reactive({ violationType: '', orderId: '', description: '', penalty: '' })

async function load() {
  loading.value = true
  error.value = ''
  try {
    items.value = await adminApi.providers({ status: status.value, keyword: keyword.value, limit: 200 })
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载失败'
  } finally {
    loading.value = false
  }
}

async function openDetail(id: string) {
  drawerVisible.value = true
  detailLoading.value = true
  try {
    detail.value = await adminApi.provider(id)
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '加载详情失败')
  } finally {
    detailLoading.value = false
  }
}

async function openReview(row: Provider) {
  reviewing.value = row
  reviewForm.reviewStatus = 'approved'
  reviewForm.city = row.city
  reviewForm.hospitalIds = [...row.hospitalIds]
  reviewForm.reason = ''
  try {
    hospitals.value = await adminApi.hospitals()
  } catch {
    hospitals.value = []
  }
  reviewVisible.value = true
}

async function submitReview() {
  if (!reviewing.value) return
  submitting.value = true
  try {
    await adminApi.reviewProvider(reviewing.value.id, {
      reviewStatus: reviewForm.reviewStatus,
      city: reviewForm.city,
      hospitalIds: reviewForm.hospitalIds,
      reason: reviewForm.reason,
    })
    ElMessage.success('审核已提交')
    reviewVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '审核失败')
  } finally {
    submitting.value = false
  }
}

async function reviewCredential(id: string, value: 'APPROVED' | 'REJECTED') {
  try {
    await adminApi.reviewCredential(id, { status: value })
    ElMessage.success('资质状态已更新')
    if (detail.value) detail.value = await adminApi.provider(detail.value.id)
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '操作失败')
  }
}

async function submitCredential() {
  if (!detail.value) return
  try {
    await adminApi.addCredential(detail.value.id, { ...credentialForm })
    ElMessage.success('已录入')
    credentialVisible.value = false
    detail.value = await adminApi.provider(detail.value.id)
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '录入失败')
  }
}

async function submitTraining() {
  if (!detail.value) return
  try {
    await adminApi.addTraining(detail.value.id, { ...trainingForm })
    ElMessage.success('已录入')
    trainingVisible.value = false
    detail.value = await adminApi.provider(detail.value.id)
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '录入失败')
  }
}

async function submitViolation() {
  if (!detail.value) return
  if (violationForm.description.trim().length < 5) {
    ElMessage.warning('情况说明至少 5 个字')
    return
  }
  try {
    await adminApi.addViolation(detail.value.id, { ...violationForm })
    ElMessage.success('已记录')
    violationVisible.value = false
    detail.value = await adminApi.provider(detail.value.id)
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '记录失败')
  }
}

void reviewing

onMounted(load)
</script>

<style scoped>
.section-head {
  margin: 18px 0 8px;
  font-size: 13px;
  font-weight: 600;
}

.add-link {
  margin-top: 6px;
}

.error {
  margin-bottom: 12px;
}
</style>
