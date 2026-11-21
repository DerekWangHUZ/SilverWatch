<script setup lang="ts">
import { reactive } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '../api/client'
import ElderCards from '../components/ElderCards.vue'
import IncidentTable from '../components/IncidentTable.vue'
import LoadState from '../components/LoadState.vue'
import { isIncidentPush, monitor } from '../composables/monitor'
import { useQuery } from '../composables/query'
import { useSession } from '../stores/session'

const id = String(useRoute().params.id)
const session = useSession()
const query = reactive(useQuery(async signal => {
  const [elder, incidents] = await Promise.all([api.elder(id, signal), api.incidents({ elder_id: id, limit: 10 }, signal)])
  return { elder, incidents: incidents.items }
}))
monitor('elder', [`elder:${id}`], query.refresh, push => isIncidentPush(push) || push.type === 'device.status.changed', 20000)
</script>
<template>
  <div class="page-head"><div><h1>监护详情</h1><p>设备状态、关联告警与照护记录</p></div>
    <RouterLink class="btn" :to="session.role === 'family' ? '/family' : '/elders'">返回列表</RouterLink></div>
  <LoadState :error="query.error" :loading="query.loading && !query.data" @retry="query.refresh()">
    <template v-if="query.data">
      <ElderCards :elders="[query.data.elder]" />
      <section class="panel section-gap">
        <div class="panel-head"><h2>近期事件</h2><RouterLink class="text-link" :to="{ path: '/incidents', query: { elder: id } }">查看历史</RouterLink></div>
        <LoadState :empty="!query.data.incidents.length" label="暂无记录"><IncidentTable :items="query.data.incidents" :elders="[query.data.elder]" :family="session.role === 'family'" /></LoadState>
      </section>
    </template>
  </LoadState>
</template>
