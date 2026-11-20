import { defineStore } from 'pinia'
import { computed, ref } from 'vue'
import { api, ApiError, bindSession } from '../api/client'
import { mockMode } from '../api/config'
import type { Credentials, Role, User } from '../api/model'

const storageKey = 'silverwatch:' + (mockMode ? 'mock' : 'api') + ':session'
export const homeFor = (role: string) => role === 'family' ? '/family' : role === 'demo' ? '/demo' : '/care'
const roles = new Set<Role>(['caregiver', 'family', 'demo'])

export const useSession = defineStore('session', () => {
  const token = ref(sessionStorage.getItem(storageKey) ?? '')
  const user = ref<User>()
  const notice = ref('')
  const role = computed(() => user.value?.role as Role | undefined)
  let restoration: Promise<void> | undefined

  function logout(reason = '') {
    sessionStorage.removeItem(storageKey)
    token.value = ''
    user.value = undefined
    notice.value = reason
  }
  function accept(profile: User) {
    if (!roles.has(profile.role as Role)) {
      logout()
      throw new Error('此账号角色未开通 Web 访问')
    }
    user.value = profile
  }
  bindSession(() => token.value, () => logout('登录会话已过期，请重新登录'))

  async function restore() {
    if (!token.value || user.value) return
    const previousToken = token.value
    restoration ??= api.me().then(profile => {
      if (token.value === previousToken) accept(profile)
    }).catch(error => {
      if (token.value === previousToken) logout(error instanceof ApiError ? error.message : '无法恢复会话，请重新登录')
    }).finally(() => { restoration = undefined })
    await restoration
  }
  async function login(body: Credentials) {
    const result = await api.login(body)
    accept(result.user)
    token.value = result.access_token
    sessionStorage.setItem(storageKey, token.value)
    notice.value = ''
  }

  return { token, user, role, notice, login, restore, logout }
})
