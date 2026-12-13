<script setup lang="ts">
import { ChevronRight, FileText } from 'lucide-vue-next'
import { computed } from 'vue'
import type { WeeklyReport } from '../api/model'
import { severityLabels } from '../labels'
import LoadState from './LoadState.vue'
import Status from './Status.vue'

const props = withDefaults(defineProps<{
  data?: WeeklyReport | null
  loading?: boolean
  error?: string
  compact?: boolean
  to?: string
}>(), { data: null, loading: false, error: '', compact: false, to: '' })

const generatedBy = computed(() => props.data?.status === 'ready' ? '大模型生成' : '规则模板')
const riskTone = computed(() => ({
  low: 'green', medium: 'amber', high: 'red', critical: 'red',
}[props.data?.content.risk_level ?? 'low']))
const trendLabel = computed(() => ({
  up: '较前半周上升', down: '较前半周下降', stable: '总体平稳',
}[props.data?.content.activity_trend ?? 'stable']))
</script>
<template>
  <section class="panel weekly-report" :class="{ compact }">
    <div class="panel-head">
      <div>
        <h2>{{ compact ? '健康周报' : '本周健康周报' }}</h2>
        <p v-if="data">{{ data.period_start }} 至 {{ data.period_end }}</p>
        <p v-else>最近 7 天</p>
      </div>
      <Status v-if="data" :tone="data.status === 'ready' ? 'blue' : 'muted'">{{ generatedBy }}</Status>
    </div>
    <div v-if="error" class="notice error" role="alert">{{ error }}</div>
    <LoadState v-else-if="loading" />
    <div v-else-if="!data" class="empty report-empty">
      <FileText :size="24" /><span>周报尚未生成</span><small>系统会在每日 08:00 后自动更新</small>
      <RouterLink v-if="to" class="text-link" :to="to">前往监护详情 <ChevronRight :size="15" /></RouterLink>
    </div>
    <template v-else>
      <div class="weekly-summary">
        <Status :tone="riskTone">{{ severityLabels[data.content.risk_level] }}</Status>
        <p>{{ data.content.summary }}</p>
      </div>
      <dl class="weekly-stats">
        <div><dt>确认跌倒</dt><dd>{{ data.content.fall_count }} 次</dd></div>
        <div><dt>未确认冲击</dt><dd>{{ data.content.near_miss_count }} 次</dd></div>
        <div><dt>活动趋势</dt><dd>{{ trendLabel }}</dd></div>
      </dl>
      <div v-if="!compact" class="weekly-detail">
        <section v-if="data.content.precursor_findings?.length">
          <h4>10 Hz 前兆与节律洞察<span v-if="data.content.proactive_risk_score != null" class="muted">（前兆分 {{ data.content.proactive_risk_score }}/100）</span></h4>
          <ul class="weekly-list"><li v-for="item in data.content.precursor_findings" :key="item">{{ item }}</li></ul>
        </section>
        <section>
          <h4>照护建议</h4>
          <ul class="weekly-list"><li v-for="item in data.content.recommendations" :key="item">{{ item }}</li></ul>
        </section>
        <section>
          <h4>给家属的说明</h4>
          <p>{{ data.content.family_summary }}</p>
        </section>
        <div v-if="data.content.knowledge_citations?.length" class="kb-citations">
          <span v-for="c in data.content.knowledge_citations" :key="c.kb_id" class="kb-pill static">{{ c.title }}</span>
        </div>
      </div>
      <p v-else class="weekly-compact-copy">{{ data.content.family_summary }}</p>
      <div v-if="to" class="panel-foot">
        <RouterLink class="text-link" :to="to">查看完整周报 <ChevronRight :size="15" /></RouterLink>
      </div>
    </template>
  </section>
</template>
