<script setup lang="ts">
withDefaults(defineProps<{ tone?: string; dot?: boolean }>(), { tone: 'muted', dot: false })
</script>
<template><span class="status" :class="'tone-' + tone"><i v-if="dot" aria-hidden="true"></i><slot /></span></template>
