import ElementPlus from 'element-plus'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import 'element-plus/dist/index.css'
import { createApp } from 'vue'

import App from './App.vue'
import { createAdminRouter } from './router'
import './styles/main.css'

const app = createApp(App)
app.use(ElementPlus, { locale: zhCn })
app.use(createAdminRouter())
app.mount('#app')

window.addEventListener('admin:unauthorized', () => {
  if (window.location.pathname !== '/login') {
    window.location.assign('/login')
  }
})
