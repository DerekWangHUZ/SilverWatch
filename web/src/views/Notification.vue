<script setup lang="ts">
import { Bell, ChevronLeft } from 'lucide-vue-next'
import { reactive } from 'vue'
import { useRoute } from 'vue-router'
import { api, ApiError } from '../api/client'
import LoadState from '../components/LoadState.vue'
import Status from '../components/Status.vue'
import { useQuery } from '../composables/query'
import { dateTime } from '../labels'

const id = String(useRoute().params.id)
const query = reactive(useQuery(async signal => {
  let cursor = 0
  for (;;) {
    const result = await api.notifications(cursor, false, signal)
    const item = result.items.find(n => n.notification_id === id)
    if (item) return item
    const next = Number(result.next_cursor)
    if (!result.next_cursor || !Number.isFinite(next) || next <= cursor) throw new ApiError(404, '此通知不存在')
    cursor = next
  }
}))
void query.refresh()
</script>
<template>
  <RouterLink class="back-link" to="/notifications"><ChevronLeft :size="17" /> 告警通知</RouterLink>
  <div class="page-head"><div><h1>通知详情</h1><p>发送给当前账号的告警通知</p></div></div>
  <LoadState :error="query.error" :loading="query.loading && !query.data" @retry="query.refresh()">
    <article v-if="query.data" class="panel">
      <div class="panel-head"><div class="panel-title-icon"><span class="stat-icon tone-blue"><Bell :size="19" /></span>
        <div><h2>{{ query.data.headline }}</h2><p>{{ dateTime(query.data.created_at) }}</p></div></div>
        <Status :tone="query.data.read_at ? 'muted' : 'blue'">{{ query.data.read_at ? '已读' : '未读' }}</Status></div>
      <div class="interpretation-body"><p>{{ query.data.family_notice }}</p></div>
      <div class="panel-foot"><RouterLink class="btn primary" :to="'/incidents/' + query.data.incident_id">查看事件与照护进度</RouterLink></div>
    </article>
  </LoadState>
</template>
