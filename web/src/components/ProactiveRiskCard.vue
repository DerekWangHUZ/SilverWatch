<script setup lang="ts">
import { Activity, BookOpen, CheckCircle2, RefreshCw, ShieldCheck } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { api, errorText } from '../api/client'
import type { KnowledgeCard, ProactiveAlert } from '../api/model'
import { dateTime, kbCategoryLabels, proactiveRiskLabels, ragModeLabels } from '../labels'
import LoadState from './LoadState.vue'
import Status from './Status.vue'

const props = defineProps<{
  elderId: string
  data?: ProactiveAlert | null
  loading?: boolean
  error?: string
  family?: boolean
  canEvaluate?: boolean
  canAck?: boolean
}>()
const emit = defineEmits<{ updated: [alert: ProactiveAlert] }>()

const busy = ref(false)
const actionError = ref('')
const ackNote = ref('')
const activeCard = ref<KnowledgeCard | null>(null)
const cardError = ref('')

const tone = computed(() => ({
  low: 'green', elevated: 'amber', high: 'red',
}[props.data?.risk_level ?? 'low'] as 'green' | 'amber' | 'red'))

async function reevaluate() {
  if (busy.value) return
  busy.value = true
  actionError.value = ''
  try {
    const next = await api.evaluateRisk(props.elderId)
    emit('updated', next)
  } catch (cause) {
    actionError.value = errorText(cause)
  } finally {
    busy.value = false
  }
}

async function acknowledge() {
  if (!props.data || busy.value) return
  busy.value = true
  actionError.value = ''
  try {
    const next = await api.ackRiskAlert(props.data.alert_id, {
      action: 'acknowledge',
      note: ackNote.value.trim() || '已安排主动干预与隐患排查',
    })
    ackNote.value = ''
    emit('updated', next)
  } catch (cause) {
    actionError.value = errorText(cause)
  } finally {
    busy.value = false
  }
}

async function openKb(kbId: string) {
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
  <section class="panel proactive-card">
    <div class="panel-head">
      <div class="panel-title-icon">
        <span class="stat-icon" :class="'tone-' + (data?.risk_level === 'high' ? 'red' : data?.risk_level === 'elevated' ? 'amber' : 'green')">
          <Activity :size="19" />
        </span>
        <div>
          <h2>10 Hz 跌倒前兆预警</h2>
          <p>个体滚动基线对比 · 从“摔倒后通知”迈向“摔倒前干预”</p>
        </div>
      </div>
      <div class="button-row">
        <Status v-if="data" :tone="tone" dot>{{ proactiveRiskLabels[data.risk_level] ?? data.risk_level }} · {{ data.risk_score }}/100</Status>
        <button v-if="canEvaluate" class="btn btn-small" :disabled="busy" @click="reevaluate">
          <RefreshCw :size="14" /> {{ busy ? '评估中…' : '重新评估' }}
        </button>
      </div>
    </div>

    <div v-if="actionError" class="notice error" role="alert">{{ actionError }}</div>
    <LoadState :loading="loading && !data" :error="error">
      <template v-if="data">
        <p class="proactive-summary">{{ family ? (data.family_tip || data.summary) : data.summary }}</p>

        <div v-if="data.signals?.length" class="signal-grid">
          <article v-for="sig in data.signals" :key="sig.code" class="signal-item">
            <div class="signal-head">
              <strong>{{ sig.label }}</strong>
              <Status :tone="sig.severity === 'high' ? 'red' : sig.severity === 'medium' ? 'amber' : 'blue'">{{ sig.delta_label }}</Status>
            </div>
            <div class="signal-compare">
              <span>基线：{{ sig.baseline_value }}</span>
              <span>近期：{{ sig.recent_value }}</span>
            </div>
            <p class="muted">{{ sig.detail }}</p>
          </article>
        </div>
        <p v-else class="muted">当前未检测到超出个体基线的跌倒前兆异常。</p>

        <div v-if="data.recommendations?.length" class="proactive-recs">
          <h4>主动防跌建议</h4>
          <ul><li v-for="rec in data.recommendations" :key="rec">{{ rec }}</li></ul>
        </div>

        <div v-if="data.knowledge_citations?.length" class="kb-citations">
          <span class="kb-label"><BookOpen :size="14" /> 循证指南</span>
          <button v-for="cite in data.knowledge_citations" :key="cite.kb_id" class="kb-pill" @click="openKb(cite.kb_id)">
            [{{ kbCategoryLabels[cite.category] ?? cite.category }}] {{ cite.title }}
          </button>
        </div>
        <div v-if="cardError" class="notice error">{{ cardError }}</div>
        <div v-if="activeCard" class="kb-drawer">
          <strong>{{ activeCard.title }}</strong>
          <small>{{ activeCard.source }}</small>
          <p>{{ activeCard.summary }}</p>
        </div>

        <div v-if="canAck && data.status === 'active' && data.risk_level !== 'low'" class="action-form">
          <label>主动干预记录</label>
          <div class="button-row">
            <input v-model="ackNote" placeholder="填写已采取的干预措施（如：已电话提醒慢起并排查夜灯）" />
            <button class="btn primary btn-small" :disabled="busy" @click="acknowledge">
              <ShieldCheck :size="14" /> 确认已干预
            </button>
          </div>
        </div>
        <div v-else-if="data.status === 'acknowledged' && !family && data.ack_at" class="muted ack-meta">
          <CheckCircle2 :size="14" /> {{ data.ack_by }} 于 {{ dateTime(data.ack_at) }} 确认干预：{{ data.ack_note }}
        </div>

        <div class="meta-foot muted">
          <span>窗口：{{ data.window_mode }}</span>
          <span v-if="data.model_meta?.rag_mode">{{ ragModeLabels[String(data.model_meta.rag_mode)] ?? data.model_meta.rag_mode }}</span>
          <span v-if="typeof data.model_meta?.latency_ms === 'number'">耗时 {{ data.model_meta.latency_ms }} ms</span>
        </div>
      </template>
    </LoadState>
  </section>
</template>
