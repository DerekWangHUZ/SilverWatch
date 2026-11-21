<script setup lang="ts">
import { RefreshCw } from 'lucide-vue-next'
import { reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'
import IncidentTable from '../components/IncidentTable.vue'
import LoadState from '../components/LoadState.vue'
import { isIncidentPush, monitor } from '../composables/monitor'
import { useQuery } from '../composables/query'
import { careLabels, sourceName } from '../labels'
import { useLive } from '../stores/live'
import { useSession } from '../stores/session'

const live = useLive()
const family = useSession().role === 'family'
const route = useRoute()
const elder = ref(typeof route.query.elder === 'string' ? route.query.elder : '')
const status = ref('')
const source = ref('')
const cursors = ref([0])
const query = reactive(useQuery(signal => api.incidents({
  care_status: status.value, elder_id: elder.value, source: source.value, cursor: cursors.value.at(-1), limit: 10,
}, signal)))
monitor('incident-list', family ? useSession().user?.bound_elder_ids.slice(0, 31).map(id => `elder:${id}` as const) ?? [] : [],
  query.refresh, isIncidentPush, family ? 20000 : 0)
function page(next?: string | null) {
  if (next == null) cursors.value.pop()
  else cursors.value.push(Number(next))
  query.clear()
  void query.refresh()
}
watch([elder, status, source], () => { cursors.value = [0]; query.clear(); void query.refresh() })
</script>
<template>
  <div class="page-head"><div><h1>{{ family ? '历史事件' : '事件工单' }}</h1>
    <p>{{ family ? '查询已绑定家人的事件与照护处理进度。' : '跟踪每次跌倒事件的现场告警与人工处置进度。' }}</p></div>
    <button class="btn" :disabled="query.loading" @click="query.refresh()"><RefreshCw :size="16" /> 刷新</button></div>
  <section class="panel">
    <div class="toolbar filter-row">
      <label>监护对象<select v-model="elder"><option value="">全部老人</option><option v-for="e in live.elders" :key="e.elder_id" :value="e.elder_id">{{ e.display_name }}</option></select></label>
      <label>照护进度<select v-model="status"><option value="">全部状态</option><option v-for="(label, key) in careLabels" :key="key" :value="key">{{ label }}</option></select></label>
      <label v-if="!family">事件来源<select v-model="source"><option value="">全部来源</option><option v-for="s in ['live', 'replay', 'synthetic']" :key="s" :value="s">{{ sourceName(s) }}</option></select></label>
    </div>
    <LoadState :error="query.error" :loading="query.loading && !query.data" :empty="!query.data?.items.length" label="没有符合条件的事件" @retry="query.refresh()">
      <IncidentTable :items="query.data?.items ?? []" :elders="live.elders" :family="family" />
    </LoadState>
    <div class="panel-foot pager"><span>第 {{ cursors.length }} 页</span>
      <div class="button-row"><button class="btn btn-small" :disabled="cursors.length < 2 || query.loading" @click="page()">上一页</button>
        <button class="btn btn-small" :disabled="!query.data?.next_cursor || query.loading" @click="page(query.data?.next_cursor)">下一页</button></div></div>
  </section>
</template>
