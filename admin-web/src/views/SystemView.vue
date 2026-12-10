<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">系统管理</h2>
        <p class="page-subtitle">员工岗位、操作日志与只读配置。密钥类配置不会在这里返回。</p>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <el-tabs v-model="tab">
      <el-tab-pane label="员工权限" name="staff">
        <el-table :data="staff" v-loading="loading" border>
          <el-table-column prop="name" label="姓名" width="130" />
          <el-table-column prop="maskedPhone" label="手机号" width="150" />
          <el-table-column label="岗位" width="130">
            <template #default="{ row }">
              <el-tag size="small" :type="row.staffRole === 'admin' ? 'danger' : 'success'">{{ ROLE_LABELS[row.staffRole] || row.staffRole }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="role" label="账号类型" width="110" />
          <el-table-column label="创建时间" width="170">
            <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="140" fixed="right">
            <template #default="{ row }">
              <el-button v-if="isAdmin" link type="primary" @click="openRole(row)">调整岗位</el-button>
              <span v-else class="muted">仅管理员</span>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="操作日志" name="audit">
        <el-table :data="logs" v-loading="loading" border>
          <el-table-column prop="createdAt" label="时间" width="170">
            <template #default="{ row }">{{ formatTime(row.createdAt) }}</template>
          </el-table-column>
          <el-table-column prop="actorId" label="操作人" width="170" />
          <el-table-column prop="actorRole" label="岗位" width="100" />
          <el-table-column prop="action" label="动作" width="200" />
          <el-table-column prop="resourceType" label="对象" width="110" />
          <el-table-column prop="resourceId" label="对象 ID" width="200" />
          <el-table-column prop="purpose" label="原因/依据" min-width="200" />
          <el-table-column prop="result" label="结果" width="90" />
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="基础配置" name="config">
        <el-descriptions :column="2" border>
          <el-descriptions-item v-for="(value, key) in info" :key="key" :label="CONFIG_LABELS[key] || key">
            {{ String(value) }}
          </el-descriptions-item>
        </el-descriptions>
        <div class="empty-hint">以上为后端只读配置；支付密钥、证书等敏感项不会返回。</div>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="roleVisible" title="调整员工岗位" width="420px">
      <el-form label-width="90px">
        <el-form-item label="员工"><el-input :model-value="current?.name" disabled /></el-form-item>
        <el-form-item label="岗位">
          <el-select v-model="roleForm.staffRole" style="width: 100%">
            <el-option v-for="(label, value) in ROLE_LABELS" :key="value" :label="label" :value="value" />
            <el-option label="取消员工权限" value="none" />
          </el-select>
        </el-form-item>
        <el-form-item label="变更原因"><el-input v-model="roleForm.reason" type="textarea" :rows="2" placeholder="写入审计日志" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="roleVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveRole">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { adminApi, type AuditLog, type StaffMember } from '@/api/admin'
import { auth } from '@/stores/auth'
import { formatTime } from '@/utils/format'

const ROLE_LABELS: Record<string, string> = {
  admin: '管理员',
  operator: '运营',
  support: '客服',
  finance: '财务',
  auditor: '审计',
}

const CONFIG_LABELS: Record<string, string> = {
  appEnv: '运行环境',
  paymentChannel: '支付通道',
  orderPayWindowMinutes: '订单支付时限（分钟）',
  familyPayRequestMinutes: '家属代付时限（分钟）',
  completionConfirmHours: '完成确认时限（小时）',
  inviteTtlMinutes: '指定邀请有效期（分钟）',
  rematchWaitMinutes: '重新匹配等待（分钟）',
  jobTickSeconds: '定时任务周期（秒）',
  settlementStatuses: '结算状态枚举',
}

const tab = ref('staff')
const staff = ref<StaffMember[]>([])
const logs = ref<AuditLog[]>([])
const info = ref<Record<string, unknown>>({})
const loading = ref(false)
const submitting = ref(false)
const roleVisible = ref(false)
const current = ref<StaffMember | null>(null)
const roleForm = reactive({ staffRole: '', reason: '' })

const isAdmin = computed(() => auth.staffRole.value === 'admin')

async function load() {
  loading.value = true
  try {
    const [staffRows, logRows, infoData] = await Promise.all([
      adminApi.staff(),
      adminApi.auditLogs(200),
      adminApi.systemInfo(),
    ])
    staff.value = staffRows
    logs.value = logRows
    info.value = infoData
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '加载失败')
  } finally {
    loading.value = false
  }
}

function openRole(row: StaffMember) {
  current.value = row
  roleForm.staffRole = row.staffRole
  roleForm.reason = ''
  roleVisible.value = true
}

async function saveRole() {
  if (!current.value) return
  submitting.value = true
  try {
    await adminApi.staffRole(current.value.id, { ...roleForm })
    ElMessage.success('岗位已更新')
    roleVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '保存失败')
  } finally {
    submitting.value = false
  }
}

onMounted(load)
</script>
