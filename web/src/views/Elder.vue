<script setup lang="ts">
import { computed, onMounted, onScopeDispose, reactive } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'
import CopilotPanel from '../components/CopilotPanel.vue'
import ElderCards from '../components/ElderCards.vue'
import ElderProfileCard from '../components/ElderProfileCard.vue'
import IncidentTable from '../components/IncidentTable.vue'
import LoadState from '../components/LoadState.vue'
import MotionChart from '../components/MotionChart.vue'
import ProactiveRiskCard from '../components/ProactiveRiskCard.vue'
import Status from '../components/Status.vue'
import WeeklyReportCard from '../components/WeeklyReportCard.vue'
import { isIncidentPush, monitor } from '../composables/monitor'
import { useQuery } from '../composables/query'
import { dateTime, edgeState } from '../labels'
import { useSession } from '../stores/session'

const id = String(useRoute().params.id)
const session = useSession()
const query = reactive(useQuery(async signal => {
  const [elder, incidents] = await Promise.all([api.elder(id, signal), api.incidents({ elder_id: id, limit: 10 }, signal)])
  return { elder, incidents: incidents.items }
}))
const report = reactive(useQuery(signal => api.report(id, signal)))
const risk = reactive(useQuery(signal => api.risk(id, signal)))
const device = reactive(useQuery(signal => {
  const deviceId = query.data?.elder.device_id
  return deviceId ? api.device(deviceId, signal) : Promise.resolve(null)
}))
const telemetry = reactive(useQuery(signal =>
  api.telemetry(id, new Date(Date.now() - 60_000).toISOString(), signal)))

const telemetryRows = computed(() => {
  const items = telemetry.data?.items ?? []
  if (!items.length) return []
  const origin = Date.parse(items[0].ts)
  return items.map(point => {
    const [x, y, z] = point.acc_g
    return {
      t: Date.parse(point.ts) - origin,
      x, y, z,
      acc: Math.sqrt(x * x + y * y + z * z),
      gyro: point.gyro_peak_dps,
      state: point.state,
    }
  })
})
const latest = computed(() => telemetry.data?.items.at(-1))

const refreshAll = async (signal?: AbortSignal) => {
  await Promise.all([query.refresh(signal), report.refresh(signal), risk.refresh(signal)])
  await Promise.all([device.refresh(signal), telemetry.refresh(signal)])
}
monitor('elder', [`elder:${id}`], refreshAll, push => isIncidentPush(push) || push.type === 'device.status.changed' || push.type === 'risk.alert.created', 20000)

let liveTimer: ReturnType<typeof setInterval> | undefined
onMounted(() => {
  liveTimer = setInterval(() => {
    if (document.hidden) return
    void device.refresh()
    void telemetry.refresh()
  }, 2000)
})
onScopeDispose(() => { if (liveTimer) clearInterval(liveTimer) })
</script>
<template>
  <div class="page-head"><div><h1>监护详情</h1><p>设备状态、实时运动与关联告警</p></div>
    <RouterLink class="btn" :to="session.role === 'family' ? '/family' : '/elders'">返回列表</RouterLink></div>
  <LoadState :error="query.error" :loading="query.loading && !query.data" @retry="query.refresh()">
    <template v-if="query.data">
      <ElderCards :elders="[query.data.elder]" />

      <div class="detail-grid section-gap">
        <ElderProfileCard :elder-id="id" :profile="query.data.elder.health_profile"
          :editable="session.role === 'caregiver'" :family="session.role === 'family'"
          @updated="profile => { if (query.data) query.data.elder.health_profile = profile }" />
        <ProactiveRiskCard :elder-id="id" :data="risk.data" :loading="risk.loading" :error="risk.error"
          :family="session.role === 'family'" :can-evaluate="session.role !== 'family'" :can-ack="session.role === 'caregiver'"
          @updated="async alert => { risk.data = alert; if (session.role !== 'family') { try { report.data = await api.report(id, undefined, true) } catch {} } }" />
      </div>

      <section class="panel section-gap">
        <div class="panel-head">
          <div><h2>实时运动</h2><p>最近 60 秒 · 基站 10 Hz 保峰</p></div>
          <Status v-if="latest" tone="blue" dot>{{ edgeState(latest.state) }}</Status>
        </div>
        <LoadState :error="telemetry.error" :loading="telemetry.loading && !telemetry.data"
          :empty="!telemetryRows.length" label="暂无实时遥测，等待穿戴端推流" @retry="telemetry.refresh()">
          <MotionChart history :rows="telemetryRows" :gap-ms="600" />
        </LoadState>
        <dl v-if="latest" class="mini-grid">
          <div><dt>合加速度峰值</dt><dd>{{ latest.acc_peak_g.toFixed(2) }} g</dd></div>
          <div><dt>角速度峰值</dt><dd>{{ latest.gyro_peak_dps.toFixed(0) }} °/s</dd></div>
          <div><dt>最近采样</dt><dd>{{ dateTime(latest.ts) }}</dd></div>
          <div><dt>穿戴链路</dt><dd>{{ query.data.elder.wearable_link ? '已连接' : '断开' }}</dd></div>
        </dl>
      </section>

      <section v-if="device.data" class="panel section-gap">
        <div class="panel-head">
          <div><h2>基站健康</h2><p>{{ device.data.device_id }} · {{ device.data.fw_version || '固件版本未知' }}</p></div>
          <Status :tone="device.data.online ? 'green' : 'muted'" dot>{{ device.data.online ? '在线' : '离线' }}</Status>
        </div>
        <dl class="mini-grid">
          <div><dt>帧接收</dt><dd>{{ device.data.frames_ok ?? '—' }} 正常 / {{ device.data.frames_bad ?? '—' }} 异常</dd></div>
          <div><dt>最近心跳</dt><dd>{{ dateTime(device.data.last_heartbeat_at) }}</dd></div>
          <div><dt>启动序号</dt><dd>{{ device.data.last_boot_id }}</dd></div>
          <div><dt>事件序号</dt><dd>{{ device.data.last_evt_seq }}</dd></div>
          <div><dt>OLED / SD</dt><dd>{{ [device.data.oled_ok, device.data.sd_ok].map(ok => ok ? '正常' : '异常').join(' / ') }}</dd></div>
          <div><dt>CSI 模式</dt><dd>{{ device.data.csi_mode }}</dd></div>
        </dl>
      </section>

      <WeeklyReportCard class="section-gap" :data="report.data" :loading="report.loading && !report.data" :error="report.error" />
      <CopilotPanel class="section-gap" :elder-id="id" :family="session.role === 'family'" />
      <section class="panel section-gap">
        <div class="panel-head"><h2>近期事件</h2><RouterLink class="text-link" :to="{ path: '/incidents', query: { elder: id } }">查看历史</RouterLink></div>
        <LoadState :empty="!query.data.incidents.length" label="暂无记录"><IncidentTable :items="query.data.incidents" :elders="[query.data.elder]" :family="session.role === 'family'" /></LoadState>
      </section>
    </template>
  </LoadState>
</template>
