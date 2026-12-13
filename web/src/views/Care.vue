<script setup lang="ts">
import { Activity, ArrowRight, BellRing, ClipboardList, Radio, RotateCw, Users, WifiOff } from 'lucide-vue-next'
import { computed, reactive } from 'vue'
import { api } from '../api/client'
import type { IncidentFilters } from '../api/model'
import IncidentTable from '../components/IncidentTable.vue'
import LoadState from '../components/LoadState.vue'
import Status from '../components/Status.vue'
import { isIncidentPush, monitor } from '../composables/monitor'
import { useQuery } from '../composables/query'
import { edgeState } from '../labels'

async function count(care_status: NonNullable<IncidentFilters>['care_status'], signal: AbortSignal) {
  let cursor = 0
  let total = 0
  do {
    const page = await api.incidents({ care_status, cursor, limit: 100 }, signal)
    total += page.items.length
    const next = Number(page.next_cursor)
    if (!page.next_cursor || next <= cursor || !Number.isFinite(next)) return total
    cursor = next
  } while (!signal.aborted)
  signal.throwIfAborted()
  return total
}
const query = reactive(useQuery(async signal => {
  const [elders, devices, incidents, open, ack, dispatched, riskAlerts] = await Promise.all([
    api.elders(signal), api.devices(signal), api.incidents({ limit: 6 }, signal),
    count('open', signal), count('acknowledged', signal), count('dispatched', signal),
    api.riskAlerts({ status: 'active', limit: 6 }, signal).catch(() => ({ items: [] })),
  ])
  return { elders: elders.items, devices: devices.items, incidents: incidents.items, open, processing: ack + dispatched, riskAlerts: riskAlerts.items }
}))
monitor('care', [], query.refresh, push => isIncidentPush(push) || push.type === 'device.status.changed' || push.type === 'risk.alert.created', 30000)
const summary = computed(() => [
  { label: '监护老人', number: query.data?.elders.length, icon: Users, tone: 'blue', unit: '位' },
  { label: '在线设备', number: query.data?.devices.filter(d => d.online).length, icon: Radio, tone: 'green', unit: '台' },
  { label: '离线设备', number: query.data?.devices.filter(d => !d.online).length, icon: WifiOff, tone: 'muted', unit: '台' },
  { label: '待处置告警', number: query.data?.open, icon: BellRing, tone: 'amber', unit: '件' },
  { label: '处理中工单', number: query.data?.processing, icon: ClipboardList, tone: 'violet', unit: '件' },
  { label: '前兆预警', number: query.data?.riskAlerts.length, icon: Activity, tone: 'amber', unit: '条' },
])
</script>
<template>
  <section class="care-hero">
    <div>
      <div class="hero-eyebrow"><Activity :size="17" /> 机构 / 社区照护</div>
      <h1>监护总览</h1>
      <p>集中查看老人状态、设备链路与跌倒告警，跟进每一条处置记录。</p>
      <RouterLink class="btn hero-btn" to="/devices"><Radio :size="17" /> 查看真机设备</RouterLink>
    </div>
    <div class="hero-radar" aria-hidden="true"><i></i><i></i><i></i><div class="radar-icon"><Activity :size="67" :stroke-width="1.5" /></div><b></b><b></b><b></b></div>
  </section>
  <div class="stat-grid">
    <article v-for="item in summary" :key="item.label" class="panel stat-card">
      <div class="stat-icon" :class="'tone-' + item.tone"><component :is="item.icon" :size="20" /></div>
      <div><p>{{ item.label }}</p><strong>{{ item.number ?? '—' }} <small v-if="item.number != null">{{ item.unit }}</small></strong></div>
    </article>
  </div>
  <div v-if="query.error && query.data" class="notice error" role="alert">{{ query.error }} <button class="btn btn-small" @click="query.refresh()">重试</button></div>
  <div class="care-grid">
    <section class="panel">
      <div class="panel-head"><div><h2>最近告警</h2><p>按工单建立时间排列</p></div>
        <button class="icon-button" aria-label="刷新监护总览" :disabled="query.loading" @click="query.refresh()"><RotateCw :size="17" /></button></div>
      <LoadState :error="query.data ? '' : query.error" :loading="query.loading && !query.data" :empty="!query.data?.incidents.length" label="暂无跌倒告警" @retry="query.refresh()">
        <IncidentTable compact :items="query.data?.incidents ?? []" :elders="query.data?.elders ?? []" />
      </LoadState>
      <div class="panel-foot"><RouterLink class="text-link" to="/incidents">查看全部工单 <ArrowRight :size="16" /></RouterLink></div>
    </section>
    <section class="panel">
      <div class="panel-head"><div><h2>设备链路</h2><p>基站连接与边缘状态</p></div><span class="stat-icon tone-green"><Radio :size="18" /></span></div>
      <LoadState :loading="query.loading && !query.data" :error="query.data ? '' : query.error" :empty="!query.data?.devices.length" @retry="query.refresh()">
        <div class="device-list"><div v-for="device in query.data?.devices.slice(0, 5)" :key="device.device_id">
          <span class="device-symbol"><Radio :size="17" /></span>
          <div><strong>{{ device.device_id }}</strong><small>{{ query.data?.elders.find(e => e.elder_id === device.elder_id)?.display_name ?? '未关联老人' }} · {{ device.online ? edgeState(device.current_edge_state) : '状态待更新' }}</small></div>
          <Status :tone="device.online ? 'green' : 'muted'" dot>{{ device.online ? '在线' : '离线' }}</Status>
        </div></div>
      </LoadState>
      <div class="panel-foot"><RouterLink class="text-link" to="/devices">设备管理 <ArrowRight :size="16" /></RouterLink></div>
    </section>
  </div>
  <section v-if="query.data?.riskAlerts.length" class="panel section-gap">
    <div class="panel-head"><div><h2>10 Hz 跌倒前兆预警</h2><p>基于日常遥测基线识别的高风险对象</p></div><Status tone="amber">主动防跌倒</Status></div>
    <div class="device-list">
      <div v-for="alert in query.data.riskAlerts" :key="alert.alert_id">
        <span class="device-symbol"><Activity :size="17" /></span>
        <div>
          <strong>{{ query.data?.elders.find(e => e.elder_id === alert.elder_id)?.display_name ?? alert.elder_id }} · {{ alert.risk_score }}/100</strong>
          <small>{{ alert.summary }}</small>
        </div>
        <RouterLink class="text-link" :to="'/elders/' + alert.elder_id">前往干预 <ArrowRight :size="15" /></RouterLink>
      </div>
    </div>
  </section>
</template>
