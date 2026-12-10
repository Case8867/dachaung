<template>
  <div class="login-page">
    <div class="login-card">
      <h1>安程医伴 · 管理后台</h1>
      <p>仅平台员工可登录，岗位权限由后端校验。</p>
      <el-form :model="form" label-position="top" @submit.prevent="submit">
        <el-form-item label="手机号">
          <el-input v-model="form.phone" maxlength="11" placeholder="员工账号手机号" />
        </el-form-item>
        <el-form-item label="密码">
          <el-input v-model="form.password" type="password" show-password placeholder="登录密码" @keyup.enter="submit" />
        </el-form-item>
        <el-alert v-if="error" :title="error" type="error" :closable="false" class="login-error" />
        <el-button type="primary" class="login-button" :loading="loading" @click="submit">登录</el-button>
      </el-form>
    </div>
  </div>
</template>

<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'

import { auth } from '@/stores/auth'

const form = reactive({ phone: '', password: '' })
const loading = ref(false)
const error = ref('')
const router = useRouter()
const route = useRoute()

async function submit() {
  if (!form.phone || !form.password) {
    error.value = '请输入手机号与密码'
    return
  }
  loading.value = true
  error.value = ''
  try {
    await auth.login(form.phone.trim(), form.password)
    const redirect = (route.query.redirect as string) || '/'
    await router.replace(redirect)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '登录失败'
  } finally {
    loading.value = false
  }
}
</script>

<style scoped>
.login-error {
  margin-bottom: 14px;
}

.login-button {
  width: 100%;
}
</style>
