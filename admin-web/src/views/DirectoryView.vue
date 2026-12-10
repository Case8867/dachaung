<template>
  <div>
    <div class="page-header">
      <div>
        <h2 class="page-title">医院目录</h2>
        <p class="page-subtitle">只有当医院状态为生效时，才会出现在患者端目录中；核验时间由后台记录。</p>
      </div>
      <div>
        <el-button :loading="loading" @click="load">刷新</el-button>
        <el-button type="primary" @click="openHospital()">新增医院</el-button>
      </div>
    </div>

    <el-tabs v-model="tab">
      <el-tab-pane label="医院与院区" name="hospitals">
        <div class="filters">
          <el-select v-model="city" placeholder="城市" clearable filterable style="width: 170px" @change="load">
            <el-option v-for="item in cities" :key="item.id" :label="item.name" :value="item.name" />
          </el-select>
          <el-button @click="load">筛选</el-button>
        </div>
        <el-alert v-if="error" :title="error" type="error" :closable="false" class="error" />
        <el-table :data="hospitals" v-loading="loading" border>
          <el-table-column prop="name" label="医院" min-width="200" />
          <el-table-column prop="city" label="城市" width="110" />
          <el-table-column prop="address" label="地址" min-width="200" />
          <el-table-column label="状态" width="100">
            <template #default="{ row }">
              <el-tag :type="row.status === 'active' ? 'success' : 'info'" size="small">{{ row.status === 'active' ? '生效' : row.status }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column label="院区数" width="90" prop="branchCount" />
          <el-table-column label="核验时间" width="160">
            <template #default="{ row }">{{ formatTime(row.lastVerifiedAt) }}</template>
          </el-table-column>
          <el-table-column label="操作" width="180" fixed="right">
            <template #default="{ row }">
              <el-button link type="primary" @click="openHospital(row)">编辑</el-button>
              <el-button link type="primary" @click="openBranchDetail(row.id)">院区</el-button>
            </template>
          </el-table-column>
        </el-table>
      </el-tab-pane>

      <el-tab-pane label="城市" name="cities">
        <div class="filters">
          <el-button type="primary" @click="cityDialog = true">新增城市</el-button>
        </div>
        <el-table :data="cities" border>
          <el-table-column prop="name" label="城市" width="140" />
          <el-table-column prop="aliases" label="别名" min-width="160">
            <template #default="{ row }">{{ (row.aliases || []).join('、') }}</template>
          </el-table-column>
          <el-table-column label="中心坐标" min-width="200">
            <template #default="{ row }">{{ row.latitude }}, {{ row.longitude }}</template>
          </el-table-column>
          <el-table-column prop="status" label="状态" width="100" />
        </el-table>
      </el-tab-pane>
    </el-tabs>

    <el-dialog v-model="hospitalDialog" :title="hospitalForm.id ? '编辑医院' : '新增医院'" width="520px">
      <el-form label-width="92px">
        <el-form-item label="医院名称"><el-input v-model="hospitalForm.name" /></el-form-item>
        <el-form-item label="城市"><el-input v-model="hospitalForm.city" /></el-form-item>
        <el-form-item label="地址"><el-input v-model="hospitalForm.address" /></el-form-item>
        <el-form-item label="就诊提示"><el-input v-model="hospitalForm.notice" type="textarea" :rows="2" /></el-form-item>
        <el-form-item label="状态">
          <el-select v-model="hospitalForm.status" style="width: 100%">
            <el-option label="生效" value="active" />
            <el-option label="暂停" value="paused" />
            <el-option label="待核验" value="pending" />
            <el-option label="停用" value="disabled" />
          </el-select>
        </el-form-item>
        <el-form-item label="本次核验">
          <el-switch v-model="hospitalForm.verified" />
          <span class="switch-hint">开启后记录核验时间与核验人</span>
        </el-form-item>
        <el-form-item label="操作原因"><el-input v-model="hospitalForm.reason" placeholder="写入审计日志" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="hospitalDialog = false">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="saveHospital">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="branchDialog" :title="`院区维护 · ${currentHospitalName}`" width="720px">
      <el-table :data="branches" size="small" border>
        <el-table-column prop="name" label="院区" width="120" />
        <el-table-column prop="address" label="地址" min-width="180" />
        <el-table-column prop="serviceStatus" label="状态" width="90" />
        <el-table-column label="科室" min-width="160">
          <template #default="{ row }">
            <el-tag v-for="dept in row.departments" :key="dept.id" size="small" closable class="tag-gap" @close="removeDepartment(dept.id)">
              {{ dept.name }}
            </el-tag>
            <el-button link type="primary" @click="addDepartment(row.id)">+ 科室</el-button>
          </template>
        </el-table-column>
        <el-table-column label="挂号渠道" min-width="180">
          <template #default="{ row }">
            <div v-for="channel in row.channels" :key="channel.id" class="channel-row">
              <span>{{ channel.type }}</span>
              <el-button link type="danger" @click="removeChannel(channel.id)">删除</el-button>
            </div>
            <el-button link type="primary" @click="addChannel(row.id)">+ 渠道</el-button>
          </template>
        </el-table-column>
      </el-table>
      <el-button type="primary" plain class="branch-add" @click="openBranchCreate">新增院区</el-button>
    </el-dialog>

    <el-dialog v-model="branchCreateVisible" title="新增院区" width="460px">
      <el-form label-width="92px">
        <el-form-item label="院区名称"><el-input v-model="branchForm.name" /></el-form-item>
        <el-form-item label="地址"><el-input v-model="branchForm.address" /></el-form-item>
        <el-form-item label="区县"><el-input v-model="branchForm.district" /></el-form-item>
        <el-form-item label="纬度"><el-input v-model="branchForm.latitude" /></el-form-item>
        <el-form-item label="经度"><el-input v-model="branchForm.longitude" /></el-form-item>
        <el-form-item label="本次核验"><el-switch v-model="branchForm.verified" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="branchCreateVisible = false">取消</el-button>
        <el-button type="primary" @click="saveBranch">保存</el-button>
      </template>
    </el-dialog>

    <el-dialog v-model="cityDialog" title="新增城市" width="420px">
      <el-form label-width="92px">
        <el-form-item label="城市名称"><el-input v-model="cityForm.name" /></el-form-item>
        <el-form-item label="别名"><el-input v-model="cityForm.aliases" placeholder="逗号分隔" /></el-form-item>
        <el-form-item label="中心纬度"><el-input v-model="cityForm.latitude" /></el-form-item>
        <el-form-item label="中心经度"><el-input v-model="cityForm.longitude" /></el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="cityDialog = false">取消</el-button>
        <el-button type="primary" @click="saveCity">保存</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { ElMessage, ElMessageBox } from 'element-plus'

import { adminApi, type Branch, type City, type Hospital, type HospitalDetail } from '@/api/admin'
import { formatTime } from '@/utils/format'

const tab = ref('hospitals')
const cities = ref<City[]>([])
const hospitals = ref<Hospital[]>([])
const city = ref('')
const loading = ref(false)
const submitting = ref(false)
const error = ref('')
const hospitalDialog = ref(false)
const branchDialog = ref(false)
const branchCreateVisible = ref(false)
const cityDialog = ref(false)
const branches = ref<Branch[]>([])
const currentHospitalId = ref('')
const currentHospitalName = ref('')

const hospitalForm = reactive({
  id: '',
  name: '',
  city: '',
  address: '',
  notice: '',
  status: 'pending',
  verified: false,
  reason: '',
})
const branchForm = reactive({
  name: '',
  address: '',
  district: '',
  latitude: '',
  longitude: '',
  verified: true,
})
const cityForm = reactive({ name: '', aliases: '', latitude: '', longitude: '' })

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [cityRows, hospitalRows] = await Promise.all([
      adminApi.cities(),
      adminApi.hospitals(city.value),
    ])
    cities.value = cityRows
    hospitals.value = hospitalRows
  } catch (err) {
    error.value = err instanceof Error ? err.message : '加载失败'
  } finally {
    loading.value = false
  }
}

function openHospital(row?: Hospital) {
  hospitalForm.id = row?.id || ''
  hospitalForm.name = row?.name || ''
  hospitalForm.city = row?.city || city.value || ''
  hospitalForm.address = row?.address || ''
  hospitalForm.notice = row?.notice || ''
  hospitalForm.status = row?.status || 'pending'
  hospitalForm.verified = false
  hospitalForm.reason = ''
  hospitalDialog.value = true
}

async function saveHospital() {
  if (!hospitalForm.name.trim() || !hospitalForm.city.trim()) {
    ElMessage.warning('医院名称与城市必填')
    return
  }
  submitting.value = true
  try {
    const payload = {
      name: hospitalForm.name.trim(),
      city: hospitalForm.city.trim(),
      address: hospitalForm.address,
      notice: hospitalForm.notice,
      status: hospitalForm.status,
      verified: hospitalForm.verified,
      reason: hospitalForm.reason,
    }
    if (hospitalForm.id) await adminApi.updateHospital(hospitalForm.id, payload)
    else await adminApi.createHospital(payload)
    ElMessage.success('已保存')
    hospitalDialog.value = false
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '保存失败')
  } finally {
    submitting.value = false
  }
}

async function openBranchDetail(hospitalId: string) {
  currentHospitalId.value = hospitalId
  const detail: HospitalDetail = await adminApi.hospital(hospitalId)
  currentHospitalName.value = detail.name
  branches.value = detail.branches
  branchDialog.value = true
}

async function refreshBranches() {
  const detail = await adminApi.hospital(currentHospitalId.value)
  branches.value = detail.branches
}

function openBranchCreate() {
  branchForm.name = ''
  branchForm.address = ''
  branchForm.district = ''
  branchForm.latitude = ''
  branchForm.longitude = ''
  branchForm.verified = true
  branchCreateVisible.value = true
}

async function saveBranch() {
  try {
    await adminApi.createBranch(currentHospitalId.value, {
      name: branchForm.name,
      address: branchForm.address,
      district: branchForm.district,
      latitude: branchForm.latitude ? Number(branchForm.latitude) : null,
      longitude: branchForm.longitude ? Number(branchForm.longitude) : null,
      verified: branchForm.verified,
    })
    ElMessage.success('已新增院区')
    branchCreateVisible.value = false
    await refreshBranches()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '保存失败')
  }
}

async function addDepartment(branchId: string) {
  const result = await ElMessageBox.prompt('科室名称', '新增科室', { inputPattern: /\S+/, inputErrorMessage: '不能为空' })
  try {
    await adminApi.addDepartment(branchId, { name: result.value.trim() })
    await refreshBranches()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '新增失败')
  }
}

async function removeDepartment(departmentId: string) {
  try {
    await ElMessageBox.confirm('删除该科室？历史订单不受影响。', '确认删除', { type: 'warning' })
    await adminApi.deleteDepartment(departmentId)
    await refreshBranches()
  } catch {
    /* 用户取消 */
  }
}

async function addChannel(branchId: string) {
  const result = await ElMessageBox.prompt('渠道类型，例如 公众号 / APP / 电话', '新增挂号渠道', { inputPattern: /\S+/ })
  try {
    await adminApi.addChannel(branchId, { type: result.value.trim() })
    await refreshBranches()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '新增失败')
  }
}

async function removeChannel(channelId: string) {
  try {
    await ElMessageBox.confirm('删除该挂号渠道？', '确认删除', { type: 'warning' })
    await adminApi.deleteChannel(channelId)
    await refreshBranches()
  } catch {
    /* 用户取消 */
  }
}

async function saveCity() {
  if (!cityForm.name.trim()) {
    ElMessage.warning('城市名称必填')
    return
  }
  try {
    await adminApi.createCity({
      name: cityForm.name.trim(),
      aliases: cityForm.aliases ? cityForm.aliases.split(/[,，]/).map((item) => item.trim()).filter(Boolean) : [],
      latitude: cityForm.latitude ? Number(cityForm.latitude) : 0,
      longitude: cityForm.longitude ? Number(cityForm.longitude) : 0,
    })
    ElMessage.success('已新增城市')
    cityDialog.value = false
    cityForm.name = ''
    cityForm.aliases = ''
    await load()
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : '保存失败')
  }
}

onMounted(load)
</script>

<style scoped>
.switch-hint {
  margin-left: 10px;
  font-size: 12px;
  color: var(--admin-muted);
}

.tag-gap {
  margin: 2px 4px 2px 0;
}

.channel-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.branch-add {
  margin-top: 12px;
}

.error {
  margin-bottom: 12px;
}
</style>
