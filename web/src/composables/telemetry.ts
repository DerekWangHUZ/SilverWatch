import { clipColumns, type Clip, type Point } from '../api/model'

export function mergePoints(previous: readonly Point[], incoming: readonly Point[], limit = 1200) {
  const byTime = new Map(previous.map(point => [Date.parse(point.ts), point]))
  for (const point of incoming) byTime.set(Date.parse(point.ts), point)
  return [...byTime.entries()].sort(([a], [b]) => a - b).slice(-limit).map(([, point]) => point)
}
export function toChartRows(points: readonly Point[]) {
  return points.map(point => ({
    t: Date.parse(point.ts), x: point.acc_g[0], y: point.acc_g[1], z: point.acc_g[2],
    acc: point.acc_peak_g, gyro: point.gyro_peak_dps, state: point.state,
  }))
}

export interface ClipSample {
  index: number
  t: number
  state: number
  gap: boolean
  x: number
  y: number
  z: number
  acc: number
  gyro: number
  gyroX: number
  gyroY: number
  gyroZ: number
}

export function normalizeClipSamples(clip: Clip) {
  const count = Math.min(...clipColumns.map(column => clip[column].length))
  const step = 1000 / clip.rate_hz
  const gapMs = Math.max(60, step * 3.05)
  const frames: ClipSample[] = []
  let skipped = false
  let dropped = 0
  let gapCount = 0
  for (let i = 0; i < count; i++) {
    const t = clip.t_rel_ms[i]
    const previous = frames.at(-1)
    if (previous && t <= previous.t) {
      dropped++
      skipped = true
      continue
    }
    const gap = !!previous && (t - previous.t > gapMs || skipped)
    skipped = false
    if (gap) gapCount++
    const gyroX = clip.gyro_x_dps[i], gyroY = clip.gyro_y_dps[i], gyroZ = clip.gyro_z_dps[i]
    frames.push({ index: i, t, gap, state: clip.state[i],
      x: clip.acc_x_g[i], y: clip.acc_y_g[i], z: clip.acc_z_g[i], acc: clip.acc_mag_g[i],
      gyroX, gyroY, gyroZ, gyro: Math.hypot(gyroX, gyroY, gyroZ) })
  }
  return { frames, step, gapMs, gapCount, truncated: count !== clip.sample_count || dropped > 0 || count < 2 }
}
