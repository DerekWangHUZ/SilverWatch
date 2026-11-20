<script setup lang="ts">
import { computed, reactive, ref, watch } from 'vue'
import { Radio, RefreshCw, Search } from 'lucide-vue-next'
import { useRoute } from 'vue-router'
import { api } from '../api/client'
import ElderCards from '../components/ElderCards.vue'
import LoadState from '../components/LoadState.vue'
import Status from '../components/Status.vue'
import { isIncidentPush, monitor } from '../composables/monitor'
import { useQuery } from '../composables/query'
import { dateTime, edgeState } from '../labels'

const devices = !!useRoute().meta.devices
const query = reactive(useQuery(async signal => {
  const [elders, units] = await Promise.all([api.elders(signal), devices ? api.devices(signal) : undefined])
  return { elders: elders.items, devices: units?.items ?? [] }
}))
const search = ref('')
const selected = ref('')
const detail = reactive(useQuery(signal => api.device(selected.value, signal)))
const matches = (value: string) => value.toLowerCase().includes(search.value.trim().toLowerCase())
const people = computed(() => query.data?.elders.filter(eld => matches(eld.display_name + ' ' + eld.device_id)) ?? [])
const units = computed(() => query.data?.devices.filter(device => matches(device.device_id + ' ' +
  (query.data?.elders.find(eld => eld.elder_id === device.elder_id)?.display_name ?? ''))) ?? [])
watch(selected, id => { detail.clear(); if (id) void detail.refresh() })
monitor('directory', [], query.refresh, push => isIncidentPush(push) || push.type === 'device.status.changed', 20000)
</script>
<template>
  <div class="page-head">
    <div><h1>{{ devices ? '设备管理' : '老人档案' }}</h1><p>{{ devices ? '查看基站在线状态与穿戴链路详情。' : '查看监护对象的设备链接、实时状态与待处理告警。' }}</p></div>
    <button class="btn" :disabled="query.loading" @click="query.refresh()"><RefreshCw :size="16" /> 刷新</button>
  </div>
  <div class="toolbar"><label class="input-wrap"><Search :size="17" /><input v-model="search" placeholder="搜索姓名或设备编号" aria-label="搜索姓名或设备编号"></label></div>
  <LoadState :error="query.error" :loading="query.loading && !query.data" :empty="devices ? !units.length : !people.length" @retry="query.refresh()">
    <ElderCards v-if="!devices" :elders="people" />
    <div v-else class="elder-grid">
      <article v-for="device in units" :key="device.device_id" class="panel elder-card">
        <div class="panel-head"><div class="person"><span class="stat-icon tone-blue"><Radio :size="19" /></span>
          <div><h3>{{ device.device_id }}</h3><p>{{ query.data?.elders.find(eld => eld.elder_id === device.elder_id)?.display_name ?? '未绑定' }}</p></div></div>
          <Status :tone="device.online ? 'green' : 'muted'" dot>{{ device.online ? '在线' : '离线' }}</Status></div>
        <div class="elder-links"><span>穿戴链路 <b>{{ device.online ? device.wearable_link ? '已连接' : '已断开' : '暂无实时状态' }}</b></span>
          <span>边缘检测 <b>{{ edgeState(device.current_edge_state) }}</b></span></div>
        <div class="elder-bottom"><span>{{ device.fw_version || '暂无固件版本' }}</span>
          <button class="text-link" :aria-expanded="selected === device.device_id" @click="selected = selected === device.device_id ? '' : device.device_id">
            {{ selected === device.device_id ? '收起' : '设备详情' }}
          </button></div>
        <LoadState v-if="selected === device.device_id" :loading="detail.loading" :error="detail.error" @retry="detail.refresh()">
          <dl v-if="detail.data" class="mini-grid"><div><dt>最近心跳</dt><dd>{{ dateTime(detail.data.last_heartbeat_at) }}</dd></div>
            <div><dt>帧接收</dt><dd>{{ detail.data.frames_ok }} 正常 / {{ detail.data.frames_bad }} 异常</dd></div>
            <div><dt>FPGA / OLED / SD</dt><dd>{{ [detail.data.fpga_ok, detail.data.oled_ok, detail.data.sd_ok].map(ok => ok ? '正常' : '异常').join(' / ') }}</dd></div>
            <div><dt>CSI 模式</dt><dd>{{ detail.data.csi_mode }}</dd></div></dl>
        </LoadState>
      </article>
    </div>
  </LoadState>
</template>
