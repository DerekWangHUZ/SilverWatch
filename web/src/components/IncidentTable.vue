<script setup lang="ts">
import { Box, ChevronRight } from 'lucide-vue-next'
import type { Elder, Incident } from '../api/model'
import { aiLabels, alarmLabels, careLabels, dateTime, sourceName } from '../labels'
import Status from './Status.vue'
defineProps<{ items: Incident[]; elders: Elder[]; compact?: boolean; family?: boolean }>()
</script>
<template>
  <div class="table-scroll" role="region" aria-label="工单列表" tabindex="0">
    <table>
      <thead><tr>
        <th>工单编号</th><th>关联老人</th><th>发生时间</th><th v-if="!compact && !family">来源 / 冲击</th>
        <th v-if="!family">现场告警</th><th>照护进度</th><th v-if="!compact">事件解读</th><th><span class="sr-only">详情</span></th>
      </tr></thead>
      <tbody><tr v-for="item in items" :key="item.incident_id">
        <td><RouterLink :to="'/incidents/' + item.incident_id" class="table-id" :title="item.incident_id">{{ item.incident_id }}</RouterLink></td>
        <td class="strong">{{ elders.find(e => e.elder_id === item.elder_id)?.display_name ?? item.elder_id }}</td>
        <td>{{ dateTime(item.confirmed_at) }}</td>
        <td v-if="!compact && !family">{{ sourceName(item.source) }} · {{ item.peak_acc_g.toFixed(2) }} g</td>
        <td v-if="!family"><Status :tone="item.edge_status === 'alarming' ? 'red' : 'muted'" dot>{{ alarmLabels[item.edge_status] ?? item.edge_status }}</Status></td>
        <td><Status :tone="item.care_status === 'open' ? 'amber' : item.care_status === 'resolved' ? 'green' : 'blue'">
          {{ careLabels[item.care_status] ?? item.care_status }}
        </Status></td>
        <td v-if="!compact"><Status :tone="item.interpretation?.is_fallback ? 'amber' : item.interpretation ? 'blue' : 'muted'">
          {{ item.interpretation?.is_fallback ? aiLabels.fallback : item.interpretation ? aiLabels[item.interpretation.status] ?? item.interpretation.status : '暂无' }}
        </Status></td>
        <td class="table-detail">
          <RouterLink v-if="!family && item.has_clip" :to="'/incidents/' + item.incident_id + '/replay'"
            :aria-label="'回放工单 ' + item.incident_id" title="3D 姿态回放" class="icon-button"><Box :size="17" /></RouterLink>
          <RouterLink :to="'/incidents/' + item.incident_id" :aria-label="'查看工单 ' + item.incident_id" class="icon-button"><ChevronRight :size="17" /></RouterLink>
        </td>
      </tr></tbody>
    </table>
  </div>
</template>
