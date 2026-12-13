<script setup lang="ts">
import { ElMessageBox } from 'element-plus/es/components/message-box/index'
import { Box, ChevronLeft, ClipboardCheck, RefreshCw, TriangleAlert } from 'lucide-vue-next'
import { computed, onScopeDispose, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api, ApiError, errorText } from '../api/client'
import type { Action } from '../api/model'
import CopilotPanel from '../components/CopilotPanel.vue'
import EventTimeline from '../components/EventTimeline.vue'
import InterpretationCard from '../components/InterpretationCard.vue'
import LoadState from '../components/LoadState.vue'
import MotionChart from '../components/MotionChart.vue'
import Status from '../components/Status.vue'
import { useIncident } from '../composables/incident'
import { isIncidentPush, monitor } from '../composables/monitor'
import { useQuery } from '../composables/query'
import { actionLabels, alarmLabels, availableActions, careLabels, dateTime, severityLabels, sourceName } from '../labels'
import { useLive } from '../stores/live'
import { useSession } from '../stores/session'
import { normalizeClipSamples } from '../composables/telemetry'

const id = String(useRoute().params.id)
const live = useLive()
const session = useSession()
const family = session.role === 'family'
const { incident, timeline, interpretation, refresh } = useIncident(() => id)
monitor('incident', family ? session.user?.bound_elder_ids.slice(0, 31).map(elder => `elder:${elder}` as const) ?? [] : [],
  refresh, push => isIncidentPush(push) && push.data.incident_id === id, 12000)
const elder = computed(() => live.elders.find(e => e.elder_id === incident.data?.elder_id))
const actions = computed(() => availableActions[(incident.data?.care_status ?? '') as keyof typeof availableActions] ?? [])
const careHistory = computed(() => timeline.data?.entries.filter(entry => entry.actor_type === 'human') ?? [])
const note = ref('')
const pending = ref<Action>()
const actionError = ref('')
const actionSuccess = ref('')
let idempotency: { fingerprint: string; key: string } | undefined
const lifespan = new AbortController()
onScopeDispose(() => lifespan.abort())
const queued = ref(false)
const aiError = ref('')
let queuedTimeout: ReturnType<typeof setTimeout> | undefined
watch(() => live.message, message => {
  if (message?.type === 'incident.ai_ready' && message.data.incident_id === id) {
    clearTimeout(queuedTimeout)
    queued.value = false
  }
}, { flush: 'sync' })
onScopeDispose(() => clearTimeout(queuedTimeout))

const clip = reactive(useQuery(signal => api.clip(id, signal)))
const clipTrack = computed(() => clip.data ? normalizeClipSamples(clip.data) : undefined)
const clipRows = computed(() => clipTrack.value?.frames ?? [])
watch(() => incident.data?.has_clip, available => { if (available && !family) void clip.refresh() })

const draftBusy = ref(false)
async function fillCareNoteDraft() {
  if (!incident.data || draftBusy.value) return
  draftBusy.value = true
  actionError.value = ''
  try {
    const res = await api.copilotDraft(incident.data.elder_id, {
      draft_type: 'care_note',
      incident_id: id,
    })
    note.value = res.content
  } catch (error) {
    actionError.value = errorText(error)
  } finally {
    draftBusy.value = false
  }
}

async function act(action: Action) {
  if (pending.value) return
  pending.value = action
  actionError.value = ''
  actionSuccess.value = ''
  try {
    if (action === 'resolve' || action === 'mark_false_alarm') {
      try {
        await ElMessageBox.confirm('请核实现场情况和处置记录。确认执行「' + actionLabels[action] + '」？', '确认工单操作', {
          confirmButtonText: '确认提交', cancelButtonText: '取消', type: 'warning',
        })
      } catch { return }
    }
    lifespan.signal.throwIfAborted()
    const text = note.value.trim()
    const fingerprint = JSON.stringify([action, text])
    if (idempotency?.fingerprint !== fingerprint) idempotency = { fingerprint, key: crypto.randomUUID() }
    await api.action(id, { action, note: text }, idempotency.key, lifespan.signal)
    idempotency = undefined
    note.value = ''
    actionSuccess.value = '已提交 · ' + actionLabels[action]
    await refresh()
  } catch (error) {
    if (lifespan.signal.aborted) return
    actionError.value = errorText(error)
    if (error instanceof ApiError && error.status === 409) await refresh()
  } finally { pending.value = undefined }
}
async function regenerate() {
  if (queued.value) return
  queued.value = true
  aiError.value = ''
  try {
    await api.regenerate(id, lifespan.signal)
    queuedTimeout = setTimeout(() => {
      queued.value = false
      void interpretation.refresh()
    }, 8000)
  } catch (error) { aiError.value = errorText(error); queued.value = false }
}
</script>
<template>
  <RouterLink to="/incidents" class="back-link"><ChevronLeft :size="17" /> {{ family ? '历史事件' : '事件工单' }}</RouterLink>
  <div class="page-head">
    <div><h1>{{ family ? '家人事件详情' : '跌倒事件详情' }}</h1><p class="mono">{{ id }}</p></div>
    <div class="button-row">
      <button class="btn" :disabled="incident.loading" @click="refresh()"><RefreshCw :size="16" /> 刷新</button>
      <RouterLink v-if="incident.data?.has_clip && !family" class="btn primary" :to="'/incidents/' + id + '/replay'"><Box :size="17" /> 3D 姿态回放</RouterLink>
    </div>
  </div>
  <LoadState :loading="incident.loading && !incident.data" :error="incident.error" @retry="refresh()">
    <template v-if="incident.data">
      <section class="panel summary-panel">
        <div class="panel-head"><div class="panel-title-icon"><span class="stat-icon tone-amber"><TriangleAlert :size="20" /></span>
          <div><h2>{{ elder?.display_name ?? incident.data.elder_id }} · 跌倒事件</h2><p>{{ dateTime(incident.data.confirmed_at) }} · {{ sourceName(incident.data.source) }}</p></div></div>
          <Status v-if="incident.data.interpretation?.severity" tone="amber">{{ severityLabels[incident.data.interpretation.severity] ?? incident.data.interpretation.severity }}</Status>
        </div>
        <dl class="summary-stats">
          <div><dt>现场告警</dt><dd><Status :tone="incident.data.edge_status === 'alarming' ? 'red' : 'green'" dot>{{ alarmLabels[incident.data.edge_status] ?? incident.data.edge_status }}</Status></dd></div>
          <div><dt>人工处置</dt><dd><Status :tone="incident.data.care_status === 'open' ? 'amber' : 'blue'" dot>{{ careLabels[incident.data.care_status] ?? incident.data.care_status }}</Status></dd></div>
          <div v-if="!family"><dt>冲击峰值</dt><dd>{{ incident.data.peak_acc_g.toFixed(2) }} g</dd></div>
          <div v-if="!family"><dt>边缘确认耗时</dt><dd>{{ incident.data.confirm_latency_ms }} ms</dd></div>
          <div v-if="family"><dt>通知</dt><dd>照护端已记录事件</dd></div>
        </dl>
      </section>
      <div class="detail-grid section-gap">
        <InterpretationCard :data="interpretation.data" :summary="incident.data.interpretation" :error="interpretation.error"
          :loading="interpretation.loading" :queued="queued" :family="family">
          <div v-if="!family" class="button-row section-gap"><button class="btn btn-small" :disabled="queued" @click="regenerate">重新生成解读</button>
            <button v-if="interpretation.error" class="btn btn-small" @click="interpretation.refresh()">重试读取</button></div>
          <div v-if="aiError" class="notice error" role="alert">{{ aiError }}</div>
        </InterpretationCard>
        <section class="panel">
          <div class="panel-head"><div><h2>{{ family ? '照护进度' : '照护记录' }}</h2><p>人工处置过程</p></div><span class="stat-icon tone-blue"><ClipboardCheck :size="19" /></span></div>
          <LoadState :error="timeline.error" :loading="timeline.loading && !timeline.data" @retry="timeline.refresh()">
            <EventTimeline :entries="careHistory" empty="暂无人工处置记录" />
          </LoadState>
          <div v-if="session.role === 'caregiver' && actions.length" class="action-form">
            <div class="label-row">
              <label for="care-note">处置备注</label>
              <button class="btn btn-small" type="button" :disabled="draftBusy" @click="fillCareNoteDraft">{{ draftBusy ? '生成中…' : 'AI 生成处置草稿' }}</button>
            </div>
            <textarea id="care-note" v-model="note" rows="2" maxlength="2000" placeholder="记录核实情况或处置安排"></textarea>
            <div class="button-row"><button v-for="action in actions" :key="action" class="btn btn-small"
              :class="{ primary: action !== 'mark_false_alarm' }" :disabled="!!pending" @click="act(action)">{{ pending === action ? '提交中…' : actionLabels[action] }}</button></div>
          </div>
          <div v-if="actionError" class="notice error inset" role="alert">{{ actionError }}</div>
          <div v-if="actionSuccess" class="notice inset" role="status">{{ actionSuccess }}</div>
        </section>
      </div>
      <section class="panel section-gap"><div class="panel-head"><div><h2>事件时间线</h2><p>边缘检测、入库、解读与人工操作</p></div></div>
        <LoadState :error="timeline.error" :loading="timeline.loading && !timeline.data" @retry="timeline.refresh()"><EventTimeline :entries="timeline.data?.entries ?? []" /></LoadState>
      </section>
      <section v-if="!family" class="panel section-gap">
        <div class="panel-head"><div><h2>事件运动波形</h2><p>回放片段</p></div><Status v-if="clip.data" tone="blue">{{ clip.data.rate_hz }} Hz</Status></div>
        <LoadState :error="clip.error" :loading="clip.loading" :empty="!clipRows.length" label="暂无可用运动片段" @retry="clip.refresh()">
          <MotionChart v-if="clipTrack" history :rows="clipRows" :gap-ms="clipTrack.gapMs" />
        </LoadState>
      </section>
      <CopilotPanel class="section-gap" :elder-id="incident.data.elder_id" :incident-id="id"
        :family="family" :can-care-note="session.role === 'caregiver' && actions.length > 0"
        @apply-care-note="text => note = text" />
    </template>
  </LoadState>
</template>
