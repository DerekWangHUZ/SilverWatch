<script setup lang="ts">
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, TooltipComponent } from 'echarts/components'
import { init, use, type EChartsType } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { clockTime, edgeStates } from '../labels'

use([LineChart, GridComponent, LegendComponent, MarkAreaComponent, MarkLineComponent, TooltipComponent, CanvasRenderer])
type Row = { gap?: boolean; t: number; x: number; y: number; z: number; acc: number; gyro: number; state: number }
const props = defineProps<{ rows: readonly Row[]; history?: boolean; dark?: boolean; cursor?: number; gapMs: number;
  impact?: number; confirmation?: number }>()
const emit = defineEmits<{ seek: [milliseconds: number] }>()
const element = ref<HTMLDivElement>()
let chart: EChartsType | undefined
let resize: ResizeObserver | undefined
let frame = 0
const colors = ['#4b91ff', '#39c49b', '#c295ff', '#f7b05b', '#5fc8df']
const stateColors = ['transparent', 'rgba(48,143,255,.065)', 'rgba(246,167,55,.17)', 'rgba(248,95,104,.13)']
const labels = ['AccX', 'AccY', 'AccZ', props.history ? '合加速度' : '合加速度峰值', props.history ? '角速度模长' : '角速度峰值']
const coords = ['x', 'y', 'z', 'acc', 'gyro'] as const
const rows = computed(() => {
  const results: (Row | { t: number })[] = []
  props.rows.forEach((row, index) => {
    const previous = props.rows[index - 1]
    if (previous && (row.t - previous.t > props.gapMs || row.gap)) results.push({ t: (previous.t + row.t) / 2 })
    results.push(row)
  })
  return results
})

function seek(event: { offsetX: number; offsetY: number }) {
  if (!chart || !props.history || !chart.containPixel({ gridIndex: 0 }, [event.offsetX, event.offsetY])) return
  const value = chart.convertFromPixel({ xAxisIndex: 0 }, event.offsetX)
  if (typeof value === 'number' && Number.isFinite(value)) emit('seek', value)
}
function render() {
  if (!chart) return
  const ink = props.dark ? '#a1b3ce' : '#59677f'
  const line = props.dark ? '#30435f' : '#e7edf5'
  const areas: [{ xAxis: number; name?: string; itemStyle?: { color: string } }, { xAxis: number }][] = []
  let start = 0
  for (let i = 1; i <= props.rows.length; i++) {
    const current = props.rows[i]
    const previous = props.rows[i - 1]
    const gap = current && (current.t - previous.t > props.gapMs || current.gap)
    if (current && !gap && current.state === previous.state) continue
    const first = props.rows[start]
    if (previous.state > 0) areas.push([
      { xAxis: first.t, name: edgeStates[previous.state], itemStyle: { color: stateColors[previous.state] } },
      { xAxis: current && !gap ? current.t : previous.t },
    ])
    if (gap) areas.push([
      { xAxis: previous.t, name: '断流', itemStyle: { color: 'rgba(135,145,163,.19)' } }, { xAxis: current.t },
    ])
    start = i
  }
  chart.setOption({
    animation: false,
    color: colors,
    grid: { left: 48, right: 60, top: 54, bottom: 35 },
    legend: { top: 10, textStyle: { color: ink }, type: 'scroll', data: labels, itemWidth: 11, itemHeight: 8 },
    tooltip: { trigger: 'axis', valueFormatter: (value: unknown) => typeof value === 'number' ? value.toFixed(2) : '—', confine: true },
    xAxis: {
      type: 'value', scale: true, splitNumber: 6, min: 'dataMin', max: 'dataMax',
      axisLabel: { color: ink, hideOverlap: true,
        formatter: (t: number) => props.history ? (t / 1000).toFixed(1) + ' s' : clockTime(t) },
      splitLine: { show: false }, axisLine: { lineStyle: { color: line } },
    },
    yAxis: [
      { type: 'value', name: 'g', nameTextStyle: { color: ink }, axisLabel: { color: ink },
        splitNumber: 4, splitLine: { lineStyle: { color: line } }, scale: true },
      { type: 'value', name: '°/s', nameTextStyle: { color: ink }, axisLabel: { color: ink },
        splitNumber: 4, splitLine: { show: false } },
    ],
    series: coords.map((key, i) => ({
      id: key, name: labels[i], type: 'line', showSymbol: false, yAxisIndex: i === 4 ? 1 : 0,
      sampling: 'lttb', lineStyle: { width: i === 3 ? 2.2 : 1.35 },
      data: rows.value.map(row => [row.t, key in row ? (row as Row)[key] : null]),
      markArea: i === 3 ? { silent: true, label: { show: false }, data: areas } : undefined,
      markLine: i === 3 ? referenceLines() : undefined,
    })),
  })
}

function referenceLines() {
  return { silent: true, symbol: 'none', data: [
    { yAxis: 3, name: '3.0 g 参考', lineStyle: { color: '#e2974b', type: 'dashed' },
      label: { position: 'insideEndTop', formatter: '3.0 g 参考', color: '#e2974b' } },
    ...[props.impact, props.confirmation, props.cursor].flatMap((value, i) => value === undefined ? [] : [{
      xAxis: value, lineStyle: { color: ['#ed9b4c', '#ee6677', '#41b9c8'][i], type: i === 2 ? 'solid' : 'dashed' },
      label: { show: i !== 2, position: 'insideEndTop', formatter: i === 0 ? '冲击' : '确认' },
    }]),
  ] }
}
function schedule() {
  if (frame) return
  frame = requestAnimationFrame(() => { frame = 0; render() })
}
onMounted(() => {
  if (!element.value) return
  chart = init(element.value)
  chart.getZr().on('click', seek)
  resize = new ResizeObserver(() => chart?.resize())
  resize.observe(element.value)
  render()
})
watch(() => props.rows, schedule)
watch(() => props.cursor, () => { chart?.setOption({ series: [{ id: 'acc', markLine: referenceLines() }] }) })
onBeforeUnmount(() => {
  cancelAnimationFrame(frame)
  resize?.disconnect()
  chart?.getZr().off('click', seek)
  chart?.dispose()
  chart = undefined
})
</script>
<template><div ref="element" class="motion-chart" :class="{ 'history-chart': history }"
  :aria-label="history ? '历史运动波形，点击曲线区域跳转' : '实时加速度和角速度曲线'" role="img"></div></template>
