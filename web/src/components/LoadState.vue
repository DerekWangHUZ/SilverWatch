<script setup lang="ts">
import { Inbox } from 'lucide-vue-next'
withDefaults(defineProps<{ loading?: boolean; error?: string; empty?: boolean; label?: string }>(), { label: '暂无数据' })
defineEmits<{ retry: [] }>()
</script>
<template>
  <div v-if="error" class="notice error" role="alert"><span>{{ error }}</span><button class="btn btn-small" @click="$emit('retry')">重试</button></div>
  <div v-else-if="loading" class="skeleton-stack" aria-busy="true" aria-label="正在加载"><i></i><i></i><i></i></div>
  <div v-else-if="empty" class="empty"><Inbox :size="24" /><span>{{ label }}</span></div>
  <slot v-else />
</template>
