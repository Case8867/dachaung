<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">套餐与价格</h2>
        <p class="page-subtitle">改价只能新增版本；历史订单的价格快照不会被修改。</p>
      </div>
      <el-button :loading="loading" @click="load">刷新</el-button>
    </div>

    <el-alert v-if="error" :title="error" type="error" :closable="false" class="error" />

    <div v-for="pkg in packages" :key="pkg.id" class="card-block">
      <div class="package-head">
        <div>
          <h3>{{ pkg.name }} <span class="code">{{ pkg.code }}</span></h3>
          <div class="muted">当前生效：{{ currentPrice(pkg) }}</div>
        </div>
        <el-button v-if="canEdit" type="primary" plain @click="openVersion(pkg)">新增价格版本</el-button>
      </div>
      <el-table :data="pkg.versions" size="small" border>
        <el-table-column prop="version" label="版本" width="80" />
        <el-table-column label="价格" width="120" align="right">
          <template #default="{ row }"><span class="money">{{ money(row.priceCents) }}</span></template>
        </el-table-column>
        <el-table-column label="生效时间" width="170">
          <template #default="{ row }">{{ formatTime(row.effectiveFrom) }}</template>
        </el-table-column>
        <el-table-column label="失效时间" width="170">
          <template #default="{ row }">{{ row.effectiveTo ? formatTime(row.effectiveTo) : '当前生效' }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100" />
      </el-table>
    </div>

    <div class="card-block">
      <div class="package-head">
        <div>
          <h3>平台抽成比例</h3>
          <div class="muted">按比例从订单实收金额中抽取，历史结算不随新规则变化。</div>
        </div>
        <el-button v-if="canCommission" type="primary" plain @click="openCommission">新增抽成版本</el-button>
      </div>
      <el-table :data="rules" size="small" border>
        <el-table-column prop="rateText" label="比例" width="100" />
        <el-table-column label="生效时间" width="170">
          <template #default="{ row }">{{ formatTime(row.effectiveFrom) }}</template>
        </el-table-column>
        <el-table-column label="失效时间" width="170">
          <template #default="{ row }">{{ row.effectiveTo ? formatTime(row.effectiveTo) : '当前生效' }}</template>
        </el-table-column>
        <el-table-column prop="status" label="状态" width="100" />
      </el-table>
    </div>

    <el-dialog v-model="versionVisible" :title="`新增价格版本 · ${versionTarget?.name || ''}`" width="440px">
      <el-form label-width="96px">
        <el-form-item label="新价格（元）">
          <el-input v-model="versionForm.priceYuan" placeholder="例如 259.00" />
        </el-form-item>
        <el-form-item label="生效日期">
          <el-date-picker v-model="versionForm.effectiveDate" type="date" value-format="YYYY-MM-DD" style="width: 100%" />
        </el-form-item>
        <el-form-item label="变更原因">
          <el-input v-model="versionForm.reason" type="textarea" :rows="2" placeholder="写入审计日志" />
        </el-form-item>
        <el-alert type="info" :closable="false" title="保存后旧版本自动失效，但历史订单金额与版本快照保持不变。" />
      </el-form>
      <template #footer>
        <el-button @click="versionVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveVersion">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="commissionVisible" title="新增抽成版本" width="420px">
      <el-form label-width="96px">
        <el-form-item label="抽成比例（%）">
          <el-input v-model="commissionForm.ratePercent" placeholder="例如 15" />
        </el-form-item>
        <el-form-item label="变更原因">
          <el-input v-model="commissionForm.reason" type="textarea" :rows="2" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="commissionVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveCommission">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { ElMessage } from 'element-plus'

import { adminApi, type CommissionRule, type ServicePackage } from '@/api/admin'
import { auth } from '@/stores/auth'
import { formatTime, money, parseYuanToCents } from '@/utils/format'

const packages = ref<ServicePackage[]>([])
const rules = ref<CommissionRule[]>([])
const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const versionVisible = ref(false)
const commissionVisible = ref(false)
const versionTarget = ref<ServicePackage | null>(null)
const versionForm = reactive({ priceYuan: '', effectiveDate: '', reason: '' })
const commissionForm = reactive({ ratePercent: '', reason: '' })

const canEdit = computed(() => auth.can(['admin', 'operator']))
const canCommission = computed(() => auth.can(['admin', 'finance']))

function currentPrice(pkg: ServicePackage): string {
  const active = pkg.versions.find((item) => !item.effectiveTo)
  return active ? money(active.priceCents) : '未配置'
}

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [packageRows, ruleRows] = await Promise.all([
      adminApi.packages(),
      adminApi.commissionRules(),
    ])
    packages.value = packageRows
    rules.value = ruleRows
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载失败'
  } finally {
    loading.value = false
  }
}

function openVersion(pkg: ServicePackage) {
  versionTarget.value = pkg
  versionForm.priceYuan = ''
  versionForm.effectiveDate = ''
  versionForm.reason = ''
  versionVisible.value = true
}

async function saveVersion() {
  if (!versionTarget.value) return
  const priceCents = parseYuanToCents(versionForm.priceYuan)
  if (!priceCents) {
    ElMessage.warning('请输入大于 0 的价格')
    return
  }
  submitting.value = true
  try {
    await adminApi.createVersion(versionTarget.value.id, {
      priceCents,
      effectiveFrom: versionForm.effectiveDate ? `${versionForm.effectiveDate} 00:00` : undefined,
      reason: versionForm.reason,
    })
    ElMessage.success('已新增价格版本')
    versionVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '保存失败')
  } finally {
    submitting.value = false
  }
}

async function saveCommission() {
  const rate = Number(commissionForm.ratePercent)
  if (!Number.isFinite(rate) || rate <= 0 || rate > 100) {
    ElMessage.warning('抽成比例需在 0–100 之间')
    return
  }
  submitting.value = true
  try {
    await adminApi.createCommissionRule({ rateBp: Math.round(rate * 100), reason: commissionForm.reason })
    ElMessage.success('已新增抽成版本')
    commissionVisible.value = false
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '保存失败')
  } finally {
    submitting.value = false
  }
}

function openCommission() {
  commissionForm.ratePercent = ''
  commissionForm.reason = ''
  commissionVisible.value = true
}

onMounted(load)
</script>

<style scoped>
.package-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}

.code {
  font-size: 12px;
  color: var(--admin-muted);
  font-weight: 400;
}

.muted {
  color: var(--admin-muted);
  font-size: 13px;
}

.error {
  margin-bottom: 12px;
}
</style>
