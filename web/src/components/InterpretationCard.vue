<script setup lang="ts">
import { BookOpen, Clock3, Sparkles } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { api, errorText } from '../api/client'
import type { Incident, Interpretation, KnowledgeCard } from '../api/model'
import { aiLabels, kbCategoryLabels, ragModeLabels, routeTierLabels, severityLabels } from '../labels'
import Status from './Status.vue'

const props = defineProps<{
  data?: Interpretation; summary?: Incident['interpretation']; error?: string; loading?: boolean;
  family?: boolean; compact?: boolean; queued?: boolean; seekable?: boolean;
}>()
const emit = defineEmits<{ seek: [anchorMs: number] }>()

const status = computed(() => props.queued || props.loading && !props.data ? 'pending'
  : props.data?.model_meta.is_fallback === true || props.summary?.is_fallback ? 'fallback'
  : props.data?.status ?? props.summary?.status ?? '')
const severity = computed(() => props.data?.severity || props.summary?.severity)
const phases = computed(() => props.data?.motion_semantics?.phases ?? [])
const activeCard = ref<KnowledgeCard | null>(null)
const cardError = ref('')

async function toggleCard(kbId: string) {
  if (activeCard.value?.kb_id === kbId) {
    activeCard.value = null
    return
  }
  cardError.value = ''
  try {
    activeCard.value = await api.knowledge(kbId)
  } catch (cause) {
    cardError.value = errorText(cause)
  }
}
</script>
<template>
  <section class="panel interpretation" :class="{ 'ai-compact': compact }">
    <div class="panel-head">
      <div class="panel-title-icon"><span class="stat-icon tone-violet"><Sparkles :size="19" /></span><div><h2>AI 事件解读</h2><p v-if="!compact">50 Hz 时序语义 · 个体画像 · 循证推理</p></div></div>
      <Status :tone="status === 'fallback' ? 'amber' : status === 'failed' ? 'red' : 'blue'">{{ aiLabels[status] ?? '暂无结果' }}</Status>
    </div>
    <div class="interpretation-body">
      <template v-if="data && status !== 'pending' && ['ready', 'fallback'].includes(status)">
        <div class="button-row"><Status v-if="severity" :tone="['high', 'critical'].includes(severity) ? 'red' : 'blue'">{{ severityLabels[severity] ?? severity }}</Status>
          <span v-if="typeof data.model_meta.latency_ms === 'number'" class="muted">解读耗时 {{ data.model_meta.latency_ms }} ms</span>
          <span v-if="!compact && data.model_meta.route_tier" class="muted">{{ routeTierLabels[String(data.model_meta.route_tier)] ?? data.model_meta.route_tier }}</span>
          <span v-if="!compact && data.model_meta.rag_mode" class="muted">{{ ragModeLabels[String(data.model_meta.rag_mode)] ?? data.model_meta.rag_mode }}</span>
        </div>
        <h3>{{ data.headline }}</h3><p>{{ family ? data.family_notice || data.narrative : data.narrative }}</p>

        <template v-if="!family && !compact && phases.length">
          <h4>50 Hz 运动阶段拆解</h4>
          <div class="phase-strip">
            <component :is="seekable ? 'button' : 'div'" v-for="ph in phases" :key="ph.phase_id"
              :type="seekable ? 'button' : undefined" class="phase-chip"
              :class="{ clickable: seekable }" @click="seekable && emit('seek', ph.anchor_ms)">
              <span class="phase-title"><Clock3 :size="13" /> {{ ph.label }} ({{ (ph.anchor_ms / 1000).toFixed(2) }}s)</span>
              <small>{{ ph.summary }}</small>
            </component>
          </div>
        </template>

        <template v-if="!family && data.risk_factors.length">
          <h4>风险要素</h4><ul class="risk-list"><li v-for="factor in data.risk_factors" :key="factor">{{ factor }}</li></ul>
        </template>

        <template v-if="!family && !compact && data.reasoning_steps?.length">
          <h4>推理依据</h4><ul class="risk-list"><li v-for="step in data.reasoning_steps" :key="step">{{ step }}</li></ul>
        </template>

        <template v-if="!family && data.recommended_actions.length">
          <h4>建议行动</h4><ol><li v-for="action in data.recommended_actions" :key="action.priority"><strong>{{ action.action }}</strong><span>{{ action.detail }}</span></li></ol>
        </template>

        <template v-if="!family && !compact && data.knowledge_citations?.length">
          <div class="kb-citations">
            <span class="kb-label"><BookOpen :size="14" /> 循证指南</span>
            <button v-for="cite in data.knowledge_citations" :key="cite.kb_id" type="button" class="kb-pill" @click="toggleCard(cite.kb_id)">
              [{{ kbCategoryLabels[cite.category] ?? cite.category }}] {{ cite.title }}
            </button>
          </div>
          <div v-if="cardError" class="notice error">{{ cardError }}</div>
          <div v-if="activeCard" class="kb-drawer">
            <strong>{{ activeCard.title }}</strong>
            <small>{{ activeCard.source }}</small>
            <p>{{ activeCard.summary }}</p>
          </div>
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
