<script setup lang="ts">
import { Bell, ChevronRight, HeartHandshake, RefreshCw } from 'lucide-vue-next'
import { reactive, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api, errorText } from '../api/client'
import type { Notification } from '../api/model'
import ElderCards from '../components/ElderCards.vue'
import LoadState from '../components/LoadState.vue'
import Status from '../components/Status.vue'
import WeeklyReportCard from '../components/WeeklyReportCard.vue'
import { isIncidentPush, monitor } from '../composables/monitor'
import { useQuery } from '../composables/query'
import { dateTime } from '../labels'
import { useSession } from '../stores/session'

const full = !!useRoute().meta.notifications
const router = useRouter()
const session = useSession()
const cursors = ref([0])
const unread = ref(false)
const active = ref('')
const error = ref('')
const query = reactive(useQuery(async signal => {
  const [elders, notices, riskAlerts] = await Promise.all([
    api.elders(signal),
    api.notifications(cursors.value.at(-1), unread.value, signal),
    full ? Promise.resolve({ items: [] }) : api.riskAlerts({ status: 'active', limit: 5 }, signal).catch(() => ({ items: [] })),
  ])
  const reports = full ? [] : await Promise.all(elders.items.map(async elder => {
    try {
      return { elder, report: await api.report(elder.elder_id, signal) }
    } catch (cause) {
      if (signal.aborted) throw cause
      return { elder, report: null }
    }
  }))
  return { elders: elders.items, notices: notices.items, next: notices.next_cursor, reports, riskAlerts: riskAlerts.items }
}))
const topics = session.user?.bound_elder_ids.slice(0, 31).map(id => `elder:${id}` as const) ?? []
monitor('family', topics, query.refresh, push => isIncidentPush(push) || push.type === 'notification.created' || push.type === 'device.status.changed', 20000)
async function open(item: Notification) {
  if (active.value) return
  active.value = item.notification_id
  error.value = ''
  try {
    if (!item.read_at) await api.read(item.notification_id)
    await router.push('/notifications/' + item.notification_id)
  } catch (cause) { error.value = errorText(cause) }
  finally { active.value = '' }
}
function page(next?: string | null) {
  if (next == null) cursors.value.pop()
  else cursors.value.push(Number(next))
  void query.refresh()
}
watch(unread, () => { cursors.value = [0]; void query.refresh() })
</script>
<template>
  <section v-if="!full" class="family-hero">
    <div><h1>家庭守护</h1><p>随时查看家人状态，了解照护进展。</p></div><HeartHandshake :size="74" :stroke-width="1.4" />
  </section>
  <div v-else class="page-head"><div><h1>告警通知</h1><p>来自已绑定监护对象的事件通知。</p></div>
    <button class="btn" :disabled="query.loading" @click="query.refresh()"><RefreshCw :size="16" /> 刷新</button></div>
  <div v-if="error" class="notice error" role="alert">{{ error }}</div>
  <LoadState :error="query.error" :loading="query.loading && !query.data" @retry="query.refresh()">
    <template v-if="query.data">
      <template v-if="!full">
        <div class="section-title"><h2>我的家人</h2><span>{{ query.data.elders.length }} 位已绑定</span></div>
        <ElderCards :elders="query.data.elders" />
        <LoadState :empty="!query.data.elders.length" label="当前账号还未绑定家人" />
        <section v-if="query.data.riskAlerts.length" class="panel section-gap">
          <div class="panel-head"><div><h2>近期主动关怀提醒</h2><p>日常活动节律变化，尚未发生跌倒</p></div><Status tone="amber">前兆预防</Status></div>
          <div class="device-list">
            <div v-for="alert in query.data.riskAlerts" :key="alert.alert_id">
              <div>
                <strong>{{ query.data.elders.find(e => e.elder_id === alert.elder_id)?.display_name ?? alert.elder_id }}</strong>
                <small>{{ alert.family_tip || alert.summary }}</small>
              </div>
              <RouterLink class="text-link" :to="'/elders/' + alert.elder_id">AI 照护问答 <ChevronRight :size="15" /></RouterLink>
            </div>
          </div>
        </section>
        <template v-if="query.data.reports.length">
          <div class="section-title"><h2>健康周报</h2><span>点击查看详情</span></div>
          <div class="report-grid">
            <WeeklyReportCard v-for="item in query.data.reports" :key="item.elder.elder_id"
              :data="item.report" compact :to="'/elders/' + item.elder.elder_id" />
          </div>
        </template>
      </template>
      <section class="panel" :class="{ 'section-gap': !full }">
        <div class="panel-head"><h2>{{ full ? '所有通知' : '近期通知' }}</h2>
          <label v-if="full" class="check-label"><input v-model="unread" type="checkbox"> 只看未读</label>
          <RouterLink v-else class="text-link" to="/notifications">查看全部 <ChevronRight :size="15" /></RouterLink>
        </div>
        <LoadState :empty="!query.data.notices.length" label="暂无通知">
          <div class="notice-list"><button v-for="item in query.data.notices.slice(0, full ? undefined : 3)" :key="item.notification_id"
            :disabled="!!active" @click="open(item)">
            <span class="stat-icon tone-blue"><Bell :size="19" /></span>
            <span class="notice-copy"><strong>{{ item.headline }}</strong><span>{{ item.family_notice }}</span><small>{{ dateTime(item.created_at) }}</small></span>
            <Status v-if="!item.read_at" tone="blue" dot>未读</Status><ChevronRight :size="18" />
          </button></div>
        </LoadState>
        <div v-if="full" class="panel-foot pager"><span>第 {{ cursors.length }} 页</span><div class="button-row">
          <button class="btn btn-small" :disabled="cursors.length < 2 || query.loading" @click="page()">上一页</button>
          <button class="btn btn-small" :disabled="!query.data.next || query.loading" @click="page(query.data.next)">下一页</button>
        </div></div>
      </section>
    </template>
  </LoadState>
</template>
