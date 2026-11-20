<script setup lang="ts">
import { Box, ChevronLeft } from 'lucide-vue-next'
import { reactive } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'
import ClipPlayer from '../components/ClipPlayer.vue'
import LoadState from '../components/LoadState.vue'
import Status from '../components/Status.vue'
import { useQuery } from '../composables/query'
import { sourceName } from '../labels'
const id = String(useRoute().params.id)
const query = reactive(useQuery(async signal => {
  const incident = await api.incident(id, signal)
  const clip = await api.clip(id, signal)
  if (clip.event_id !== incident.event_id) throw new Error('回放片段与当前事件不匹配')
  return { incident, clip }
}))
void query.refresh()
</script>
<template>
  <RouterLink :to="'/incidents/' + id" class="back-link"><ChevronLeft :size="17" /> 返回事件详情</RouterLink>
  <div class="page-head"><div><h1>3D 姿态回放</h1><p class="mono">{{ id }}</p></div>
    <Status v-if="query.data" tone="blue"><Box :size="15" /> {{ sourceName(query.data.incident.source) }}</Status></div>
  <LoadState :loading="query.loading && !query.data" :error="query.error" @retry="query.refresh()">
    <ClipPlayer v-if="query.data" :key="query.data.clip.event_id" :clip="query.data.clip" />
  </LoadState>
</template>
