<script setup lang="ts">
import { Pause, Play, RotateCcw, View } from 'lucide-vue-next'
import { Quaternion } from 'three'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import type { Clip } from '../api/model'
import { edgeState } from '../labels'
import { advanceTime, poseAt, prepareClip } from '../three/pose'
import { createStage } from '../three/stage'
import MotionChart from './MotionChart.vue'
import Status from './Status.vue'

const props = defineProps<{ clip: Clip }>()
const sequence = prepareClip(props.clip)
const holder = ref<HTMLDivElement>()
const time = ref(sequence.start)
const running = ref(false)
const speed = ref(1)
const fps = ref<number>()
const webglError = ref('')
const gap = ref(false)
const state = ref(sequence.frames[0]?.state)
const progress = computed(() => (time.value / 1000).toFixed(2) + ' s')
const orientation = new Quaternion()
let stage: ReturnType<typeof createStage> | undefined
let timer: number | undefined
let previous = 0
let visibleAt = 0
let rendered = 0
let measuredAt = 0
let position = sequence.start

function draw(next: number, report = true) {
  position = next
  const result = poseAt(sequence.frames, next, orientation)
  if (result.frame) {
    stage?.update(orientation, result.frame.state, result.gap ? result.frame.t : next, sequence.impact, result.gap)
    state.value = result.frame.state
  }
  gap.value = result.gap
  if (report) time.value = next
}
function scheduleTick() {
  if (running.value && !document.hidden && timer === undefined) timer = requestAnimationFrame(tick)
}
function cancelTick() {
  if (timer !== undefined) cancelAnimationFrame(timer)
  timer = undefined
}
function tick(now: number) {
  timer = undefined
  if (!running.value || document.hidden) return
  const dt = previous ? now - previous : 0
  previous = now
  const next = advanceTime(position, dt, speed.value, sequence.end)
  const report = now - visibleAt > 40 || next === sequence.end
  draw(next, report)
  if (report) visibleAt = now
  if (stage) {
    rendered++
    if (now - measuredAt >= 1000) {
      fps.value = Math.round(rendered * 1000 / (now - measuredAt))
      rendered = 0
      measuredAt = now
    }
  }
  if (next >= sequence.end) pause()
  else scheduleTick()
}
function pause() {
  running.value = false
  cancelTick()
  time.value = position
}
function play() {
  if (running.value || sequence.frames.length < 2) return
  if (position >= sequence.end) draw(sequence.start)
  running.value = true
  previous = 0
  rendered = 0
  measuredAt = performance.now()
  fps.value = undefined
  scheduleTick()
}
function seek(value: number) {
  if (!Number.isFinite(value)) return
  draw(Math.min(sequence.end, Math.max(sequence.start, value)))
  previous = 0
}
defineExpose({ seek })
function visibility() {
  cancelTick()
  previous = 0
  rendered = 0
  measuredAt = performance.now()
  if (!document.hidden) {
    draw(position)
    scheduleTick()
  }
}
onMounted(() => {
  if (!holder.value || !sequence.frames.length) return
  try { stage = createStage(holder.value); draw(sequence.start) }
  catch { webglError.value = '此浏览器无法启动 WebGL 2，仍可播放并查看同步波形。' }
  document.addEventListener('visibilitychange', visibility)
})
onBeforeUnmount(() => {
  pause()
  document.removeEventListener('visibilitychange', visibility)
  stage?.dispose()
})
</script>
<template>
  <div v-if="!sequence.frames.length" class="panel empty">回放片段为空</div>
  <template v-else>
    <div class="replay-grid">
      <section class="panel stage-panel">
        <div class="stage-head"><div><h2>姿态视口</h2><p>拖动旋转 · 滚轮缩放</p></div>
          <button class="btn btn-small" :disabled="!!webglError" @click="stage?.reset()"><View :size="16" /> 重置视角</button></div>
        <div v-if="webglError" class="notice stage-notice" role="status">{{ webglError }}</div>
        <div ref="holder" class="stage"></div>
        <div class="stage-footer"><span><i class="legend-dot blue"></i> 人体动作示意</span><span><i class="legend-dot green"></i> IMU 设备姿态估计</span>
          <span v-if="fps != null" class="fps">实测 {{ fps }} FPS</span></div>
      </section>
      <section class="panel playback-panel">
        <div class="panel-head"><div><h2>回放控制</h2><p>{{ clip.rate_hz }} Hz · {{ sequence.frames.length }} 帧</p></div></div>
        <div class="playback-inner">
          <div class="playback-clock"><strong data-testid="replay-time">{{ progress }}</strong><Status :tone="gap ? 'amber' : 'blue'">{{ gap ? '数据间隔' : edgeState(state) }}</Status></div>
          <label class="range-label">时间轴<input type="range" aria-label="回放进度" :min="sequence.start" :max="sequence.end" step="any" :value="time"
            :disabled="sequence.frames.length < 2" @input="seek(Number(($event.target as HTMLInputElement).value))"></label>
          <div class="button-row">
            <button class="btn primary" :disabled="sequence.frames.length < 2" @click="running ? pause() : play()">
              <Pause v-if="running" :size="16" /><Play v-else :size="16" />{{ running ? '暂停' : '播放' }}</button>
            <button class="btn" :disabled="sequence.frames.length < 2" @click="seek(sequence.start); play()"><RotateCcw :size="16" /> 重播</button>
            <label class="speed-label">倍速<select v-model.number="speed" aria-label="回放速度"><option :value=".5">0.5×</option><option :value="1">1×</option><option :value="2">2×</option></select></label>
          </div>
          <div class="keyframes">
            <button class="btn" :disabled="sequence.impact == null" @click="seek(sequence.impact ?? 0)"><i class="legend-dot amber"></i> 冲击帧 <span>{{ sequence.impact == null ? '缺失' : (sequence.impact / 1000).toFixed(2) + ' s' }}</span></button>
            <button class="btn" :disabled="sequence.confirmation == null" @click="seek(sequence.confirmation ?? 0)"><i class="legend-dot red"></i> 确认帧 <span>{{ sequence.confirmation == null ? '缺失' : (sequence.confirmation / 1000).toFixed(2) + ' s' }}</span></button>
          </div>
          <p class="muted">佩戴方向未标定。姿态为相对估计，航向可能漂移，人体模型仅用于理解事件。</p>
          <div v-if="sequence.truncated || sequence.gapCount || !sequence.gravityReference" class="notice">
            {{ sequence.truncated ? '片段不完整，部分关键帧不可定位。' : '' }}
            {{ sequence.gapCount ? '检测到 ' + sequence.gapCount + ' 处缺帧，间隔内保留上一帧姿态。' : '' }}
            {{ !sequence.gravityReference ? '缺少稳定重力参考，倾斜估计可信度较低。' : '' }}
          </div>
        </div>
      </section>
    </div>
    <section class="panel section-gap">
      <div class="panel-head"><div><h2>事件运动波形</h2><p>时间相对冲击点 · 点击图表定位</p></div><Status tone="blue">历史片段 · {{ clip.rate_hz }} Hz</Status></div>
      <MotionChart history :rows="sequence.frames" :gap-ms="sequence.gapMs" :cursor="time" :impact="sequence.impact" :confirmation="sequence.confirmation" @seek="seek" />
    </section>
  </template>
</template>
