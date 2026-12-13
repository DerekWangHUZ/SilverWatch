<script setup lang="ts">
import { Box, ChevronLeft } from 'lucide-vue-next'
import { reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'
import ClipPlayer from '../components/ClipPlayer.vue'
import InterpretationCard from '../components/InterpretationCard.vue'
import LoadState from '../components/LoadState.vue'
import Status from '../components/Status.vue'
import { useQuery } from '../composables/query'
import { sourceName } from '../labels'

const id = String(useRoute().params.id)
const playerRef = ref<InstanceType<typeof ClipPlayer> | null>(null)
const query = reactive(useQuery(async signal => {
  const [incident, clip, interpretation] = await Promise.all([
    api.incident(id, signal),
    api.clip(id, signal),
    api.interpretation(id, signal).catch(() => undefined),
  ])
  if (clip.event_id !== incident.event_id) throw new Error('回放片段与当前事件不匹配')
  return { incident, clip, interpretation }
}))
void query.refresh()

function jumpToPhase(anchorMs: number) {
  playerRef.value?.seek(anchorMs)
}
</script>
<template>
  <RouterLink :to="'/incidents/' + id" class="back-link"><ChevronLeft :size="17" /> 返回事件详情</RouterLink>
  <div class="page-head"><div><h1>3D 姿态回放</h1><p class="mono">{{ id }}</p></div>
    <Status v-if="query.data" tone="blue"><Box :size="15" /> {{ sourceName(query.data.incident.source) }}</Status></div>
  <LoadState :loading="query.loading && !query.data" :error="query.error" @retry="query.refresh()">
    <template v-if="query.data">
      <ClipPlayer ref="playerRef" :key="query.data.clip.event_id" :clip="query.data.clip" />
      <InterpretationCard v-if="query.data.interpretation" class="section-gap" :data="query.data.interpretation" seekable @seek="jumpToPhase" />
    </template>
  </LoadState>
</template>
