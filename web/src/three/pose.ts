import { MathUtils, Quaternion, Vector3 } from 'three'
import type { Clip } from '../api/model'
import { normalizeClipSamples, type ClipSample } from '../composables/telemetry'

interface PoseFrame extends ClipSample {
  q: Quaternion
}

export function prepareClip(clip: Clip) {
  const samples = normalizeClipSamples(clip)
  const { step, gapMs, gapCount } = samples
  const frames: PoseFrame[] = []
  const attitude = new Quaternion()
  const adjustment = new Quaternion()
  const identity = new Quaternion()
  const sensorUp = new Vector3()
  const worldUp = new Vector3(0, 0, 1)
  const gyro = new Vector3()
  const bias = new Vector3()
  let gravityReference = false

  // Estimate a small gyro offset only from a stationary opening segment, if present.
  const opening = samples.frames.slice(0, 10)
  if (opening.length === 10 && opening.every((frame, i) =>
    frame.index === i && !frame.gap && frame.state === 0 && Math.abs(frame.acc - 1) < 0.12 && frame.gyro < 4)) {
    for (const frame of opening) bias.add(gyro.set(frame.gyroX, frame.gyroY, frame.gyroZ))
    bias.divideScalar(opening.length)
  }
  for (const sample of samples.frames) {
    const previous = frames.at(-1)
    const interval = previous ? sample.t - previous.t : step
    sensorUp.set(sample.x, sample.y, sample.z)
    gyro.set(sample.gyroX, sample.gyroY, sample.gyroZ).sub(bias)
    const speed = gyro.length()
    if (previous && !sample.gap && speed > 0) {
      adjustment.setFromAxisAngle(gyro.divideScalar(speed), MathUtils.degToRad(speed) * interval / 1000)
      attitude.multiply(adjustment).normalize()
    }
    // With low linear acceleration, measured specific force approximates the
    // vertical. Correct tilt only. Gravity cannot observe yaw. Never integrate a gap.
    const norm = sensorUp.length()
    if (norm > 0.82 && norm < 1.18 && sample.gyro < 60) {
      sensorUp.normalize().applyQuaternion(attitude)
      adjustment.setFromUnitVectors(sensorUp, worldUp)
      const gain = !gravityReference ? 1 : 1 - Math.exp(-Math.min(interval, step * 2) / 420)
      attitude.premultiply(adjustment.slerp(identity, 1 - gain)).normalize()
      gravityReference = true
    }
    frames.push({ ...sample, q: attitude.clone() })
  }

  const impactFrame = frames.find(frame => frame.index === clip.impact_index && Math.abs(frame.t) <= gapMs && frame.state === 2)
  const confirmFrame = frames.find((frame, index) => frame.index === clip.confirm_index && frame.state === 3 &&
    frame.t > (impactFrame?.t ?? 0) &&
    // The backend may clamp an out-of-range confirm index to the last sample.
    (index < frames.length - 1 || frames[index - 1]?.state === 2))
  const impact = impactFrame?.t
  const confirmation = confirmFrame?.t
  const truncated = samples.truncated || impact === undefined || confirmation === undefined
  return { frames, gapMs, gapCount, truncated, gravityReference, impact, confirmation,
    start: frames[0]?.t ?? 0, end: frames.at(-1)?.t ?? 0 }
}

export function poseAt(frames: readonly PoseFrame[], t: number, orientation: Quaternion) {
  if (!frames.length) return { frame: undefined, gap: false }
  let low = 0, high = frames.length - 1
  while (low < high) {
    const mid = Math.ceil((low + high) / 2)
    if (frames[mid].t <= t) low = mid
    else high = mid - 1
  }
  const frame = frames[low], next = frames[low + 1]
  orientation.copy(frame.q)
  if (next && t > frame.t && !next.gap) orientation.slerp(next.q, (t - frame.t) / (next.t - frame.t))
  return { frame, gap: !!next?.gap && t > frame.t }
}

export function advanceTime(time: number, deltaMs: number, speed: number, end: number) {
  return Math.min(end, time + Math.max(0, deltaMs) * speed)
}
