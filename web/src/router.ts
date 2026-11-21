import type { Pinia } from 'pinia'
import { createRouter, createWebHistory } from 'vue-router'
import { homeFor, useSession } from './stores/session'
import type { Role } from './api/model'

export function makeRouter(pinia: Pinia) {
  const all: Role[] = ['caregiver', 'family', 'demo']
  const router = createRouter({
    history: createWebHistory(import.meta.env.BASE_URL),
    scrollBehavior: () => ({ top: 0 }),
    routes: [
      { path: '/', redirect: '/care' },
      { path: '/login', name: 'login', component: () => import('./views/Login.vue'), meta: { title: '登录' } },
      { path: '/care', component: () => import('./views/Care.vue'), meta: { roles: ['caregiver'], title: '监护总览' } },
      { path: '/elders', component: () => import('./views/Elders.vue'), meta: { roles: ['caregiver'], title: '老人档案' } },
      { path: '/elders/:id', component: () => import('./views/Elder.vue'), meta: { roles: ['caregiver', 'family'], title: '监护详情' } },
      { path: '/devices', component: () => import('./views/Elders.vue'), meta: { roles: ['caregiver'], title: '设备管理', devices: true } },
      { path: '/incidents', component: () => import('./views/Incidents.vue'), meta: { roles: all, title: '事件工单' } },
      { path: '/incidents/:id', component: () => import('./views/Incident.vue'), meta: { roles: all, title: '事件详情' } },
      { path: '/incidents/:id/replay', component: () => import('./views/Replay.vue'), meta: { roles: all, title: '3D 姿态回放' } },
      { path: '/family', component: () => import('./views/Family.vue'), meta: { roles: ['family'], title: '家庭守护' } },
      { path: '/notifications', component: () => import('./views/Family.vue'), meta: { roles: ['family'], title: '告警通知', notifications: true } },
      { path: '/demo', component: () => import('./views/Demo.vue'), meta: { roles: ['caregiver', 'demo'], title: '实时演示', dark: true } },
      { path: '/notifications/:id', component: () => import('./views/Notification.vue'), meta: { roles: ['family'], title: '通知详情' } },
      { path: '/:pathMatch(.*)*', component: () => import('./views/NotFound.vue'), meta: { title: '页面不存在', roles: all } },
    ],
  })
  router.beforeEach(async route => {
    const session = useSession(pinia)
    await session.restore()
    if (route.name === 'login') return session.user ? homeFor(session.user.role) : true
    if (!session.user) return { name: 'login', query: { redirect: route.fullPath } }
    const permitted = route.meta.roles as Role[] | undefined
    if (!session.role || !permitted?.includes(session.role)) return homeFor(session.user.role)
    if (session.role === 'family' && route.path.startsWith('/elders/') &&
        !session.user.bound_elder_ids.includes(String(route.params.id))) return '/family'
  })
  return router
}
