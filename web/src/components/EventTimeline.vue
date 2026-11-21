<script setup lang="ts">
import type { Timeline } from '../api/model'
import { dateTime } from '../labels'
defineProps<{ entries: Timeline['entries']; empty?: string }>()
const actors = { edge: '边缘', cloud: '云端', ai: '解读', human: '照护' }
</script>
<template>
  <ol v-if="entries.length" class="timeline">
    <li v-for="(entry, index) in entries" :key="entry.event + entry.ts + index" :class="'actor-' + entry.actor_type">
      <div><strong>{{ entry.summary }}</strong><small>{{ actors[entry.actor_type] }} · {{ dateTime(entry.ts) }}</small></div>
    </li>
  </ol>
  <p v-else class="muted timeline-empty">{{ empty ?? '暂无时间线记录' }}</p>
</template>
