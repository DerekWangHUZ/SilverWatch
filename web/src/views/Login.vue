<script setup lang="ts">
import { Activity, ArrowRight, Eye, EyeOff, LockKeyhole, Radio, ShieldCheck, UserRound } from 'lucide-vue-next'
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { errorText } from '../api/client'
import { mockMode } from '../api/config'
import { homeFor, useSession } from '../stores/session'
import Status from '../components/Status.vue'

const route = useRoute()
const router = useRouter()
const session = useSession()
const username = ref('')
const password = ref('')
const visible = ref(false)
const pending = ref(false)
const error = ref('')
async function logIn() {
  if (pending.value) return
  pending.value = true
  error.value = ''
  try {
    await session.login({ username: username.value.trim(), password: password.value })
    const redirect = route.query.redirect
    const target = typeof redirect === 'string' && redirect.startsWith('/') && !redirect.startsWith('//') && redirect !== '/care'
      ? redirect : homeFor(session.user?.role ?? '')
    await router.replace(target)
  } catch (cause) { error.value = errorText(cause) }
  finally { pending.value = false }
}
function fill(account: string) {
  username.value = account
  password.value = 'demo1234'
}
</script>

<template>
  <div class="login-layout">
    <div class="login-visual">
      <div class="brand"><img src="/mark.svg" width="43" height="43" alt=""><span><strong>银龄守望</strong><small>SilverWatch</small></span></div>
      <div class="login-story">
        <div class="login-eyebrow"><span></span> 居家养老跌倒监护平台</div>
        <h1>让每一次异常<br>都能及时得到回应。</h1>
        <p>从穿戴感知到照护处置，实时掌握老人状态与事件进展。</p>
        <div class="signal-visual" aria-hidden="true">
          <Activity :size="155" :stroke-width="1.2" />
          <i></i><i></i><i></i>
        </div>
      </div>
      <div class="login-capabilities">
        <span><Radio :size="16" /> 实时状态</span><span><ShieldCheck :size="16" /> 事件处置</span><span><Activity :size="16" /> 3D 姿态回放</span>
      </div>
    </div>
    <div class="login-main">
      <form class="login-form" @submit.prevent="logIn">
        <Status :tone="mockMode ? 'amber' : 'blue'" dot>{{ mockMode ? 'Mock 演示环境' : 'SilverWatch 登录' }}</Status>
        <h2>欢迎登录</h2>
        <p class="muted">使用已分配的账号进入监护平台。</p>
        <label for="username">账号</label>
        <div class="input-wrap"><UserRound :size="17" /><input id="username" v-model="username" autocomplete="username" required maxlength="64" placeholder="请输入账号"></div>
        <label for="password">密码</label>
        <div class="input-wrap"><LockKeyhole :size="17" /><input id="password" v-model="password" autocomplete="current-password" :type="visible ? 'text' : 'password'" required maxlength="128" placeholder="请输入密码">
          <button class="icon-button" type="button" :aria-label="visible ? '隐藏密码' : '显示密码'" @click="visible = !visible"><EyeOff v-if="visible" :size="17" /><Eye v-else :size="17" /></button>
        </div>
        <div v-if="error || session.notice" class="notice error" role="alert">{{ error || session.notice }}</div>
        <button class="btn primary login-submit" :disabled="pending" type="submit">{{ pending ? '正在登录…' : '登录' }} <ArrowRight :size="17" /></button>
        <div v-if="mockMode" class="mock-accounts">
          <span>填入模拟账号</span>
          <div class="button-row"><button class="btn btn-small" type="button" @click="fill('caregiver_demo')">照护员</button>
            <button class="btn btn-small" type="button" @click="fill('family_demo')">家属</button>
            <button class="btn btn-small" type="button" @click="fill('demo')">评委</button></div>
        </div>
      </form>
    </div>
  </div>
</template>
