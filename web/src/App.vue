<script setup lang="ts">
import { Activity, Bell, ClipboardList, HeartPulse, LayoutGrid, LogOut, Menu, MonitorPlay, Radio, ShieldCheck, Users, X } from 'lucide-vue-next'
import { computed, onErrorCaptured, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { mockMode } from './api/config'
import { useLive } from './stores/live'
import { homeFor, useSession } from './stores/session'
import { roleNames } from './labels'
import LoadState from './components/LoadState.vue'
import Status from './components/Status.vue'

const session = useSession()
const live = useLive()
const route = useRoute()
const router = useRouter()
const menu = ref(false)
const viewError = ref('')
const nav = computed(() => {
  if (session.role === 'family') return [
    { to: '/family', title: '家庭守护', icon: HeartPulse },
    { to: '/notifications', title: '告警通知', icon: Bell },
    { to: '/incidents', title: '历史事件', icon: ClipboardList },
  ]
  if (session.role === 'demo') return [
    { to: '/demo', title: '实时演示', icon: MonitorPlay },
    { to: '/incidents', title: '事件工单', icon: ClipboardList },
  ]
  return [
    { to: '/care', title: '监护总览', icon: LayoutGrid },
    { to: '/elders', title: '老人档案', icon: Users },
    { to: '/devices', title: '设备管理', icon: Radio },
    { to: '/incidents', title: '事件工单', icon: ClipboardList },
    { to: '/demo', title: '实时演示', icon: MonitorPlay },
  ]
})
const connectionText = computed(() => ({
  offline: '实时未连接', connecting: '正在连接', syncing: '同步快照', online: mockMode ? '模拟推送已连接' : '实时已连接', retrying: '正在重连',
}[live.status]))
const active = (path: string) => route.path === path || route.path.startsWith(path + '/')
watch(() => route.path, () => { menu.value = false; viewError.value = '' })
watch(() => session.token, token => {
  if (!token && route.name !== 'login') void router.replace({ name: 'login', query: { redirect: route.fullPath } })
})
onErrorCaptured(() => { viewError.value = '页面遇到异常，请重新加载当前页面。'; return false })
const reload = () => window.location.reload()
</script>

<template>
  <RouterView v-if="route.name === 'login'" />
  <div v-else-if="session.user && session.role" class="shell" :class="{ 'theme-dark': route.meta.dark, 'theme-family': session.role === 'family' }">
    <button v-if="menu" class="mobile-scrim" aria-label="关闭菜单" @click="menu = false"></button>
    <aside class="sidebar" :class="{ 'is-open': menu }">
      <RouterLink class="brand" :to="homeFor(session.role)">
        <img src="/mark.svg" alt="" width="39" height="39">
        <span><strong>银龄守望</strong><small>SilverWatch</small></span>
      </RouterLink>
      <div class="sidebar-nav">
        <div class="side-label">{{ roleNames[session.role] }}</div>
        <RouterLink v-for="item in nav" :key="item.to" :to="item.to" class="nav-item"
          :class="{ selected: active(item.to) }" :aria-current="active(item.to) ? 'page' : undefined">
          <component :is="item.icon" :size="18" /><span>{{ item.title }}</span>
        </RouterLink>
      </div>
      <div class="side-footer">
        <div class="platform"><ShieldCheck :size="17" /><span>端边云协同监护</span></div>
        <div class="account">
          <span class="avatar">{{ session.user.display_name.slice(-1) }}</span>
          <span class="account-name">{{ session.user.display_name }}<small>{{ roleNames[session.role] }}</small></span>
          <button class="icon-button" title="退出登录" aria-label="退出登录" @click="session.logout()"><LogOut :size="17" /></button>
        </div>
      </div>
    </aside>
    <div class="shell-content">
      <header class="topbar">
        <button class="icon-button mobile-menu" :aria-label="menu ? '关闭菜单' : '打开菜单'" @click="menu = !menu">
          <X v-if="menu" :size="21" /><Menu v-else :size="21" />
        </button>
        <div class="breadcrumb"><span>{{ roleNames[session.role] }}</span><b>/</b><strong>{{ route.meta.title }}</strong></div>
        <div class="top-status">
          <Status :tone="mockMode ? 'amber' : 'blue'">{{ mockMode ? 'Mock · 合成数据' : 'API · 实时服务' }}</Status>
          <Status :tone="live.status === 'online' ? 'green' : 'muted'" dot>{{ connectionText }}</Status>
        </div>
      </header>
      <main class="content" :key="route.path">
        <div v-if="viewError" class="panel notice error" role="alert">{{ viewError }} <button class="btn" @click="reload">重新加载</button></div>
        <RouterView v-else v-slot="{ Component }"><component :is="Component" /></RouterView>
      </main>
      <footer class="app-footer"><Activity :size="14" /> 银龄守望 <span>SilverWatch</span></footer>
    </div>
  </div>
  <div v-else class="startup-shell"><LoadState loading /></div>
</template>
