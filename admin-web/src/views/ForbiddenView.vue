<template>
  <div class="forbidden">
    <h2>无权访问</h2>
    <p>当前岗位没有该菜单的权限。前端隐藏只是提示，实际校验以后端为准。</p>
    <el-button type="primary" @click="router.replace('/')">返回工作台</el-button>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from 'vue-router'

const router = useRouter()
</script>

<style scoped>
.forbidden {
  padding: 48px;
  text-align: center;
  color: var(--admin-muted);
}
</style>
