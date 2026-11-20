<script setup lang="ts">
import { homeFor, useSession } from '../stores/session'
const session = useSession()
</script>
<template>
  <section class="panel empty not-found">
    <h1>页面不存在</h1>
    <p>请检查地址，或返回工作台。</p>
    <RouterLink class="btn primary" :to="homeFor(session.role ?? '')">返回首页</RouterLink>
  </section>
</template>
