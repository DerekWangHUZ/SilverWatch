<script setup lang="ts">
import { Activity, Box, ChevronRight, CircleStop, Cloud, Cpu, HeartPulse, Pause, Play, Radio, RotateCw, Watch } from 'lucide-vue-next'
import { computed, onScopeDispose, reactive, ref, shallowRef, watch } from 'vue'
import { api, ApiError, errorText } from '../api/client'
import { mockMode } from '../api/config'
import { isNumber, isPoint, isRecord, type Point, type Run } from '../api/model'
import EventTimeline from '../components/EventTimeline.vue'
import InterpretationCard from '../components/InterpretationCard.vue'
import LoadState from '../components/LoadState.vue'
import MotionChart from '../components/MotionChart.vue'
import Status from '../components/Status.vue'
import { useIncident } from '../composables/incident'
import { useQuery } from '../composables/query'
import { mergePoints, toChartRows } from '../composables/telemetry'
import { alarmLabels, careLabels, clockTime, edgeCodes, edgeState } from '../labels'
import { useLive } from '../stores/live'
import { useSession } from '../stores/session'

const live = useLive()
const session = useSession()
const demoElder = 'eld_demo_01'
const storageKey = 'silverwatch:run:' + (mockMode ? 'mock' : 'api') + ':' + session.user?.user_id
const knownSynthetic = new Set(['fall_lying', 'fall_getup', 'quick_sitdown', 'outage_replay'])
const historical = new Set((import.meta.env.VITE_DEMO_RECORDED_SCENARIOS || '').split(',').map((id: string) => id.trim()))
const sceneNames: Record<string, string> = {
  fall_lying: '跌倒后持续躺卧', fall_getup: '跌倒后自行起身', quick_sitdown: '快速坐下', outage_replay: '断网补传模拟',
}
const sceneDescriptions: Record<string, string> = {
  fall_lying: '呈现冲击、静止确认与持续现场告警。',
  fall_getup: '观察现场告警解除和人工工单的独立状态。',
  quick_sitdown: '观察确认窗口内的运动恢复与疑似排除。',
  outage_replay: '观察缓冲事件在模拟网络恢复后补传。',
}
interface ActiveRun { run: Run; from: number; scenario: string; until?: number }
const active = shallowRef<ActiveRun>()
try {
  const stored = sessionStorage.getItem(storageKey)
  const value: unknown = stored ? JSON.parse(stored) : null
  if (isRecord(value) && isRecord(value.run) && typeof value.run.run_id === 'string' &&
      typeof value.run.status === 'string' && typeof value.run.device_id === 'string' &&
      typeof value.scenario === 'string' && isNumber(value.from) && Number.isFinite(new Date(value.from).getTime()) &&
      (value.until === undefined || isNumber(value.until) && Number.isFinite(new Date(value.until).getTime()))) {
    active.value = value as unknown as ActiveRun
  }
} catch { /* Ignore a stale local session entry. */ }

const mode = ref<'replay' | 'device'>('replay')
const elderChoice = ref('')
const elderId = computed(() => mode.value === 'replay' ? demoElder : elderChoice.value)
const elder = computed(() => live.elders.find(e => e.elder_id === elderId.value))
const deviceElders = computed(() => live.elders.filter(e => e.device_id && e.device_id !== 'bs-replay01'))
watch(deviceElders, list => { if (!list.some(e => e.elder_id === elderChoice.value)) elderChoice.value = list[0]?.elder_id ?? '' })

const scenarioQuery = reactive(useQuery(signal => api.scenarios(signal)))
void scenarioQuery.refresh()
const selected = ref(active.value?.scenario ?? '')
watch(() => scenarioQuery.data, data => { if (!selected.value) selected.value = data?.items[0]?.scenario_id ?? '' })
const selection = computed(() => scenarioQuery.data?.items.find(s => s.scenario_id === selected.value))
const busy = ref(false)
const commandError = ref('')
const syncError = ref('')
const runError = ref('')
const precursorBusy = ref(false)
const precursorNote = ref('')
async function triggerPrecursorSeed() {
  if (precursorBusy.value || !elderId.value) return
  precursorBusy.value = true
  commandError.value = ''
  try {
    const res = await api.seedPrecursor(elderId.value)
    precursorNote.value = `前兆评分 ${res.alert.risk_score}/100（${(res.alert.signals ?? []).map(s => s.label).join('、')}）`
  } catch (error) {
    commandError.value = errorText(error)
  } finally {
    precursorBusy.value = false
  }
}
const associationError = ref('')
const pendingAlert = ref<{ status: 'pending' | 'cancelled'; peak?: number; at: number }>()
const clearAlert = ref('')
const incidentId = ref('')
const pointBuffer = shallowRef<Point[]>([])
const frozen = shallowRef<Point[]>()
const span = ref(30)
const clock = ref(Date.now())
const windowStart = computed(() => active.value && mode.value === 'replay' ? active.value.from : clock.value - 120000)
const rows = computed(() => {
  const points = frozen.value ?? pointBuffer.value
  const from = Date.parse(points.at(-1)?.ts ?? '') - span.value * 1000
  return toChartRows(points.filter(p => Date.parse(p.ts) >= from))
})
const sample = computed(() => pointBuffer.value.at(-1))
const activeState = computed(() => sample.value?.state ?? elder.value?.current_edge_state)
const runLabel = computed(() => ({
  running: '运行中', finished: '场景结束', cancelled: '已停止', failed: '运行失败', error: '运行失败',
}[active.value?.run.status ?? ''] ?? active.value?.run.status ?? '等待启动'))
const sourceLabel = computed(() => mode.value === 'device' ? '设备采集 · 监护视图'
  : mockMode || knownSynthetic.has(active.value?.scenario ?? selected.value) ? '合成模拟数据'
  : historical.has(active.value?.scenario ?? selected.value) ? '历史实测数据重放' : '重放 · 数据来源待确认')
const canStop = computed(() => active.value?.run.status === 'running')
const { incident, timeline, interpretation, refresh: refreshIncident, clear } = useIncident(() => incidentId.value)
const scope = new AbortController()
let display = new AbortController()
let snapshotQueue = Promise.resolve()
let lastDeviceRefresh = 0
let scheduled: ReturnType<typeof setTimeout> | undefined
let off: (() => void) | undefined
const POLL_MS = 1800
let polling = false

function saveRun(value: ActiveRun) {
  active.value = value
  sessionStorage.setItem(storageKey, JSON.stringify(value))
}
function inRun(ts: number, run = active.value) {
  return !!run && ts >= run.from && (run.until == null || ts <= run.until)
}
function append(points: Point[]) {
  const from = windowStart.value
  const until = mode.value === 'replay' ? active.value?.until : undefined
  pointBuffer.value = mergePoints(pointBuffer.value, points.filter(p => {
    const time = Date.parse(p.ts)
    return time >= from && (until == null || time <= until)
  }))
}
function resetDisplay() {
  display.abort()
  display = new AbortController()
  syncError.value = ''
  pointBuffer.value = []
  frozen.value = undefined
  pendingAlert.value = undefined
  clearAlert.value = ''
  associationError.value = ''
  clear()
  incidentId.value = ''
}

async function fetchSnapshot(signal: AbortSignal) {
  if (signal.aborted) return
  const id = elderId.value
  const selectedMode = mode.value
  const current = active.value
  if (!id || (selectedMode === 'replay' && !current)) return

  try {
    const until = selectedMode === 'replay' && current?.until != null ? new Date(current.until).toISOString() : undefined
    const [telemetry, events] = await Promise.all([
      api.telemetry(id, new Date(windowStart.value).toISOString(), signal, until),
      api.incidents({ elder_id: id, limit: 30 }, signal),
    ])
    if (signal.aborted || selectedMode !== mode.value || id !== elderId.value) return
    append(telemetry.items.filter(isPoint))
    const matches = events.items.filter(i => selectedMode === 'device'
      ? i.source === 'live' && i.device_id === elder.value?.device_id
      : i.device_id === current?.run.device_id && ['replay', 'synthetic'].includes(i.source) && inRun(Date.parse(i.confirmed_at)))
    if (selectedMode === 'replay' && matches.length > 1) {
      clear()
      incidentId.value = ''
      associationError.value = '同一设备时间窗内出现多个工单，无法确定本次演示关联。'
    } else {
      associationError.value = ''
      const candidate = matches[0]?.incident_id ?? ''
      if (candidate !== incidentId.value) { clear(); incidentId.value = candidate }
      if (candidate) await refreshIncident(signal)
    }
    if (!signal.aborted) syncError.value = ''
  } catch (error) {
    if (!signal.aborted) {
      syncError.value = errorText(error)
      throw error
    }
  }
}
function sync(signal: AbortSignal) {
  const scoped = AbortSignal.any([signal, scope.signal, display.signal])
  // Reconnect and event-triggered snapshots must apply in request order.
  snapshotQueue = snapshotQueue.catch(() => {}).then(() => fetchSnapshot(scoped))
  return snapshotQueue
}
function refreshSoon() {
  clearTimeout(scheduled)
  scheduled = setTimeout(() => { void sync(scope.signal).catch(() => {}) }, 180)
}
watch([mode, elderId], () => {
  off?.()
  resetDisplay()
  if (elderId.value) off = live.listen('demo', [`elder:${elderId.value}`], sync)
  refreshSoon()
}, { immediate: true })

watch(() => live.message, message => {
  if (!message) return
  const data = message.data
  const device = mode.value === 'device' ? elder.value?.device_id : active.value?.run.device_id
  if (!device && !busy.value) return
  if (message.type === 'telemetry.batch' && message.topic === `elder:${elderId.value}` && data.device_id === device) {
    if (Array.isArray(data.points)) append(data.points.filter(isPoint))
  } else if (message.type === 'incident.suspected' && data.device_id === device && typeof data.occurred_at === 'string') {
    const at = Date.parse(data.occurred_at)
    if (mode.value === 'device' || inRun(at)) {
      pendingAlert.value = { status: data.status === 'cancelled' ? 'cancelled' : 'pending', at,
        peak: typeof data.impact_acc_g === 'number' ? data.impact_acc_g : pendingAlert.value?.peak }
    }
  } else if (message.type === 'incident.created' && data.device_id === device) {
    pendingAlert.value = undefined
    refreshSoon()
  } else if (typeof data.incident_id === 'string' && data.incident_id === incidentId.value) {
    if (typeof data.clear_reason === 'string') clearAlert.value = '现场告警已解除'
    refreshSoon()
  }
}, { flush: 'sync' })

async function poll() {
  clock.value = Date.now()
  if (!document.hidden && elderId.value && clock.value - lastDeviceRefresh > 7500) {
    lastDeviceRefresh = clock.value
    const id = elderId.value
    void api.elder(id, scope.signal).then(profile => {
      if (!scope.signal.aborted && id === elderId.value) {
        live.elders = live.elders.map(item => item.elder_id === id ? profile : item)
      }
    }).catch(() => {})
  }
  const current = active.value
  if (polling || document.hidden || !current || current.run.status !== 'running') return
  polling = true
  try {
    const run = await api.run(current.run.run_id, scope.signal)
    if (run.run_id === active.value?.run.run_id) {
      runError.value = ''
      if (run.status !== 'running') {
        saveRun({ ...current, run, until: Date.now() })
        refreshSoon()
      }
    }
  } catch (error) {
    if (scope.signal.aborted || current.run.run_id !== active.value?.run.run_id) return
    if (error instanceof ApiError && error.status === 404) {
      active.value = undefined
      sessionStorage.removeItem(storageKey)
      if (mode.value === 'replay') resetDisplay()
      runError.value = '上次演示记录已失效，请重新启动。'
    } else {
      runError.value = errorText(error)
    }
  } finally { polling = false }
}
const interval = setInterval(() => { void poll() }, POLL_MS)
onScopeDispose(() => { clearInterval(interval); clearTimeout(scheduled); off?.(); scope.abort() })

async function start() {
  if (!selection.value || busy.value || canStop.value) return
  busy.value = true
  commandError.value = ''
  runError.value = ''
  const scenario = selection.value.scenario_id
  const from = Date.now()
  try {
    const run = await api.startRun({ scenario_id: scenario, elder_id: demoElder, speed: 1, simulate_outage: scenario === 'outage_replay' })
    saveRun({ run, from, scenario })
    if (!scope.signal.aborted && mode.value === 'replay') { resetDisplay(); refreshSoon() }
  } catch (error) { commandError.value = errorText(error) }
  finally { busy.value = false }
}
async function stop() {
  if (!active.value || !canStop.value || busy.value) return
  const current = active.value
  busy.value = true
  commandError.value = ''
  try {
    await api.stopRun(current.run.run_id)
    const run = await api.run(current.run.run_id)
    saveRun({ ...current, run, until: run.status === 'running' ? undefined : Date.now() })
    if (!scope.signal.aborted) refreshSoon()
  } catch (error) { commandError.value = errorText(error) }
  finally { busy.value = false }
}

const observedGap = computed(() => sample.value && clock.value - Date.parse(sample.value.ts) > 1800 && (canStop.value || mode.value === 'device'))
const events = computed(() => {
  const entries = timeline.data?.entries ?? []
  if (!pendingAlert.value || incident.data) return entries
  return [{ ts: new Date(pendingAlert.value.at).toISOString(), actor_type: 'edge' as const,
    event: pendingAlert.value.status, summary: pendingAlert.value.status === 'pending' ? '冲击触发待确认窗口' : '运动恢复，边缘排除疑似跌倒' }]
})
</script>
<template>
  <div class="demo-top">
    <div><div class="demo-kicker"><Radio :size="16" /> SILVERWATCH LIVE</div><h1>实时监护演示</h1><p>从边缘感知到云端处置，跟踪跌倒事件的完整链路。</p></div>
    <div class="demo-mode button-row">
      <button class="btn" :class="{ selected: mode === 'replay' }" @click="mode = 'replay'">场景重放</button>
      <button v-if="!mockMode" class="btn" :class="{ selected: mode === 'device' }" @click="mode = 'device'">设备监护</button>
    </div>
  </div>
  <div class="demo-layout">
    <div class="demo-left">
      <section class="panel demo-scene">
        <div class="panel-head"><div><h2>{{ mode === 'replay' ? '演示场景' : '监护对象' }}</h2><p>{{ sourceLabel }}</p></div><Status :tone="canStop ? 'green' : 'muted'" dot>{{ mode === 'replay' ? runLabel : '设备采集' }}</Status></div>
        <div class="demo-panel-inner">
          <template v-if="mode === 'replay'">
            <LoadState :loading="scenarioQuery.loading" :error="scenarioQuery.error" :empty="!scenarioQuery.data?.items.length" @retry="scenarioQuery.refresh()">
              <label class="sr-only" for="scene">选择演示场景</label><select id="scene" v-model="selected" :disabled="canStop || busy">
                <option v-for="scene in scenarioQuery.data?.items" :key="scene.scenario_id" :value="scene.scenario_id">{{ sceneNames[scene.scenario_id] ?? scene.title }}</option>
              </select>
              <p class="scene-description">{{ selection ? sceneDescriptions[selection.scenario_id] ?? selection.description : '请选择场景' }}</p>
              <div class="button-row"><button class="btn primary" :disabled="busy || canStop || !selection" @click="start"><Play :size="15" /> 启动演示</button>
                <button class="btn" :disabled="!canStop || busy" @click="stop"><CircleStop :size="15" /> 停止</button>
                <button class="btn" :disabled="precursorBusy" @click="triggerPrecursorSeed">{{ precursorBusy ? '注入中…' : '模拟前兆异常' }}</button></div>
              <p v-if="precursorNote" class="muted">{{ precursorNote }}</p>
            </LoadState>
          </template>
          <template v-else>
            <label class="sr-only" for="device-elder">选择监护对象</label>
            <select id="device-elder" v-model="elderChoice"><option v-if="!deviceElders.length" value="">暂无监护设备</option>
              <option v-for="person in deviceElders" :key="person.elder_id" :value="person.elder_id">{{ person.display_name }}</option></select>
          </template>
          <div v-if="commandError || syncError || (mode === 'replay' && runError)" class="notice error" role="alert">
            {{ commandError || syncError || runError }}
            <button v-if="syncError" class="btn btn-small" @click="refreshSoon()">重试同步</button>
            <button v-else-if="runError && canStop" class="btn btn-small" @click="poll()">重试状态</button>
          </div>
        </div>
      </section>
      <section class="panel demo-device">
        <div class="panel-head"><div><h2>{{ elder?.display_name ?? '设备状态' }}</h2><p>{{ active?.run.device_id && mode === 'replay' ? active.run.device_id : elder?.device_id ?? '等待连接' }}</p></div><HeartPulse :size="22" class="device-accent" /></div>
        <div class="demo-panel-inner">
          <div class="demo-io"><Radio :size="16" /> 基站 <Status :tone="elder?.device_online ? 'green' : 'muted'" dot>{{ elder ? elder.device_online ? '在线' : '离线' : '待同步' }}</Status></div>
          <div class="demo-io"><Watch :size="16" /> 穿戴 <Status :tone="elder?.device_online && elder.wearable_link ? 'green' : 'muted'" dot>{{ !elder?.device_online ? '待同步' : elder.wearable_link ? '已连接' : '断开' }}</Status></div>
          <div class="edge-stack"><div v-for="(code, index) in edgeCodes" :key="code" class="edge-line"
            :class="{ current: activeState === index || typeof activeState === 'string' && activeState.toUpperCase() === code }">
            <i :class="'state-dot state-' + index"></i><span>{{ edgeState(index) }}</span><code>{{ code }}</code></div></div>
        </div>
      </section>
    </div>
    <div class="demo-center">
      <section class="panel live-chart-panel">
        <div class="panel-head"><div class="panel-title-icon"><span class="stat-icon tone-blue"><Activity :size="20" /></span><div><h2>实时运动信号</h2><p>{{ sample ? '采样于 ' + clockTime(sample.ts) : '等待遥测数据' }}</p></div></div><Status tone="blue">10 Hz 遥测</Status></div>
        <div class="chart-toolbar">
          <label>时间窗 <select v-model.number="span"><option :value="15">15 秒</option><option :value="30">30 秒</option><option :value="60">60 秒</option></select></label>
          <button class="btn btn-small" :disabled="!rows.length" @click="frozen = frozen ? undefined : pointBuffer"><Play v-if="frozen" :size="14" /><Pause v-else :size="14" />{{ frozen ? '继续滚动' : '暂停观察' }}</button>
        </div>
        <MotionChart :rows="rows" :gap-ms="500" dark />
        <div class="chart-foot">
          <span v-if="observedGap" class="gap-warning">遥测断流 · 正在等待数据</span>
          <span v-else-if="frozen">波形已暂停，后台持续接收</span>
          <span v-else><i class="legend-dot green"></i> {{ sample ? '最新状态 ' + edgeState(sample.state) : '启动场景后显示运动数据' }}</span>
          <span>橙 / 红区表示待确认 / 已确认，灰区表示采样间隔</span>
        </div>
      </section>
      <section class="panel pipeline">
        <div class="panel-head"><div><h2>数据链路</h2><p>{{ mockMode ? '模拟事件链路' : '端边云数据路径' }}</p></div><button class="icon-button" aria-label="重新同步" @click="refreshSoon()"><RotateCw :size="16" /></button></div>
        <div class="pipeline-flow"><span><Watch :size="18" /> 穿戴采样</span><ChevronRight :size="15" /><span><Cpu :size="18" /> 边缘判定</span><ChevronRight :size="15" /><span><Cloud :size="18" /> 云端入库</span><ChevronRight :size="15" /><span><HeartPulse :size="18" /> 解读与照护</span></div>
      </section>
    </div>
    <div class="demo-right">
      <section class="panel">
        <div class="panel-head"><div><h2>事件跟踪</h2><p>{{ associationError ? '待人工核对' : incident.data ? '已关联跌倒工单' : '等待边缘事件' }}</p></div><Status v-if="incident.data" tone="red" dot>已确认</Status></div>
        <div class="demo-panel-inner">
          <div v-if="associationError" class="notice error">{{ associationError }}</div>
          <div v-else-if="incident.data" class="track-detail">
            <div class="track-peak"><strong>{{ incident.data.peak_acc_g.toFixed(2) }}</strong><span>g 冲击峰值</span></div>
            <div class="track-status"><div><small>现场告警</small><Status :tone="incident.data.edge_status === 'alarming' ? 'red' : 'green'">{{ alarmLabels[incident.data.edge_status] ?? incident.data.edge_status }}</Status></div>
              <div><small>人工处置</small><Status tone="blue">{{ careLabels[incident.data.care_status] ?? incident.data.care_status }}</Status></div></div>
            <p v-if="clearAlert" class="muted">{{ clearAlert }}</p>
            <div class="button-row"><RouterLink class="btn btn-small" :to="'/incidents/' + incidentId">查看工单</RouterLink>
              <RouterLink v-if="incident.data.has_clip" class="btn primary btn-small" :to="'/incidents/' + incidentId + '/replay'"><Box :size="16" /> 3D 回放</RouterLink>
              <Status v-else tone="muted">片段待上传</Status></div>
          </div>
          <div v-else-if="pendingAlert" class="track-detail">
            <Status :tone="pendingAlert.status === 'pending' ? 'amber' : 'green'" dot>{{ pendingAlert.status === 'pending' ? '疑似跌倒 · 确认中' : '本次疑似事件已排除' }}</Status>
            <div v-if="pendingAlert.peak != null" class="track-peak"><strong>{{ pendingAlert.peak.toFixed(2) }}</strong><span>g 冲击峰值</span></div>
          </div>
          <p v-else class="muted">暂无本次场景告警。</p>
        </div>
      </section>
      <InterpretationCard compact :data="interpretation.data" :summary="incident.data?.interpretation" :error="interpretation.error"
        :loading="!!incident.data && (interpretation.loading || !incident.data.interpretation && runLabel === '运行中')" />
    </div>
    <section class="panel demo-timeline">
      <div class="panel-head"><div><h2>事件时间线</h2><p>冲击、确认、告警及照护节点</p></div></div>
      <EventTimeline :entries="events" empty="等待本次运行的事件" />
    </section>
  </div>
</template>
