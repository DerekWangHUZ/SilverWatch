<script setup lang="ts">
import { ChevronRight, HeartPulse, Radio, Watch } from 'lucide-vue-next'
import type { Elder } from '../api/model'
import { edgeState, dateTime } from '../labels'
import Status from './Status.vue'
defineProps<{ elders: Elder[] }>()
</script>
<template>
  <div class="elder-grid">
    <article v-for="elder in elders" :key="elder.elder_id" class="panel elder-card">
      <div class="panel-head">
        <div class="person"><span class="avatar">{{ elder.display_name.charAt(0) }}</span>
          <div><h3>{{ elder.display_name }}</h3><p>{{ [elder.age ? elder.age + ' 岁' : '', elder.living_mode].filter(Boolean).join(' · ') }}</p></div></div>
        <Status :tone="elder.current_edge_state.toLowerCase() === 'fall_confirmed' ? 'red' : elder.current_edge_state.toLowerCase() === 'fall_pending' ? 'amber' : 'muted'">
          {{ edgeState(elder.current_edge_state) }}
        </Status>
      </div>
      <div class="elder-links">
        <span><Radio :size="17" /> 基站 <b>{{ !elder.device_id ? '未绑定' : elder.device_online ? '在线' : '离线' }}</b></span>
        <span><Watch :size="17" /> 穿戴 <b>{{ !elder.device_online ? '暂无实时状态' : elder.wearable_link ? '已连接' : '断开' }}</b></span>
      </div>
      <div class="elder-bottom"><span>更新 {{ dateTime(elder.last_seen_at) }}</span>
        <RouterLink :to="'/elders/' + elder.elder_id" class="text-link">监护详情 <ChevronRight :size="15" /></RouterLink></div>
      <RouterLink v-if="elder.active_incident_id" :to="'/incidents/' + elder.active_incident_id" class="elder-alert"><HeartPulse :size="16" /> 有待处置事件 <ChevronRight :size="14" /></RouterLink>
    </article>
  </div>
</template>
