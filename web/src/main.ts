import { createApp } from 'vue'
import { createPinia } from 'pinia'
import 'element-plus/theme-chalk/base.css'
import 'element-plus/theme-chalk/el-message-box.css'
import 'element-plus/theme-chalk/el-overlay.css'
import 'element-plus/theme-chalk/el-button.css'
import './style.css'
import App from './App.vue'
import { makeRouter } from './router'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia).use(makeRouter(pinia)).mount('#app')
