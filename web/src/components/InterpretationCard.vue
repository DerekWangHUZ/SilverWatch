<script setup lang="ts">
import { Sparkles } from 'lucide-vue-next'
import type { Interpretation, Incident } from '../api/model'
import { aiLabels, severityLabels } from '../labels'
import Status from './Status.vue'
import { computed } from 'vue'
const props = defineProps<{
  data?: Interpretation; summary?: Incident['interpretation']; error?: string; loading?: boolean;
  family?: boolean; compact?: boolean; queued?: boolean;
}>()
const status = computed(() => props.queued || props.loading && !props.data ? 'pending'
  : props.data?.model_meta.is_fallback === true || props.summary?.is_fallback ? 'fallback'
  : props.data?.status ?? props.summary?.status ?? '')
const severity = computed(() => props.data?.severity || props.summary?.severity)
</script>
<template>
  <section class="panel interpretation" :class="{ 'ai-compact': compact }">
    <div class="panel-head">
      <div class="panel-title-icon"><span class="stat-icon tone-violet"><Sparkles :size="19" /></span><div><h2>AI 事件解读</h2><p v-if="!compact">风险分级与处置建议</p></div></div>
      <Status :tone="status === 'fallback' ? 'amber' : status === 'failed' ? 'red' : 'blue'">{{ aiLabels[status] ?? '暂无结果' }}</Status>
    </div>
    <div class="interpretation-body">
      <template v-if="data && status !== 'pending' && ['ready', 'fallback'].includes(status)">
        <div class="button-row"><Status v-if="severity" :tone="['high', 'critical'].includes(severity) ? 'red' : 'blue'">{{ severityLabels[severity] ?? severity }}</Status>
          <span v-if="typeof data.model_meta.latency_ms === 'number'" class="muted">解读耗时 {{ data.model_meta.latency_ms }} ms</span></div>
        <h3>{{ data.headline }}</h3><p>{{ family ? data.family_notice || data.narrative : data.narrative }}</p>
        <template v-if="!family && data.risk_factors.length">
          <h4>风险要素</h4><ul class="risk-list"><li v-for="factor in data.risk_factors" :key="factor">{{ factor }}</li></ul>
        </template>
        <template v-if="!family && data.recommended_actions.length">
          <h4>建议行动</h4><ol><li v-for="action in data.recommended_actions" :key="action.priority"><strong>{{ action.action }}</strong><span>{{ action.detail }}</span></li></ol>
        </template>
      </template>
      <p v-else-if="error" class="notice error" role="alert">{{ error }}</p>
      <p v-else-if="status === 'pending'" class="muted">正在生成解读，事件详情已可查看。</p>
      <p v-else-if="status === 'failed'" class="muted">本次解读生成失败，照护流程仍可继续。</p>
      <p v-else class="muted">{{ summary?.headline || '暂无事件解读。' }}</p>
      <slot />
    </div>
  </section>
</template>
