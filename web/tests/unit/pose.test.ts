import { Quaternion, Vector3 } from 'three'
import { describe, expect, it } from 'vitest'
import shortFixture from '../../../docs/contracts/fixtures/clip_fall_lying.json'
import { parseClip } from '../../src/api/model'
import { sceneClip } from '../../src/mocks/scenes'
import { advanceTime, poseAt, prepareClip } from '../../src/three/pose'

const clip = () => sceneClip('test-incident', 'test-event', 'fall_lying')

describe('timestamp-based IMU replay', () => {
  it('preserves seconds, 50 Hz data, and the two keyframes', () => {
    const track = prepareClip(parseClip(clip()))
    expect(track.frames).toHaveLength(751)
    expect(track.impact).toBe(0)
    expect(track.confirmation).toBeCloseTo(1520)
    expect(track.truncated).toBe(false)
    expect(track.gapCount).toBe(0)
    expect(track.frames.at(-1)?.state).toBe(3)
  })
  it('rejects the raw wire fixture as a REST clip', () => {
    expect(shortFixture.body.rows.length).toBeGreaterThan(0)
    expect(shortFixture.body.columns).toContain('Timestamp_ms')
    expect(shortFixture.body.impact_index).toBeGreaterThanOrEqual(0)
    expect(() => parseClip(shortFixture)).toThrow('格式无效')
  })
  it('does not fabricate keyframes for short and empty responses', () => {
    const data = clip()
    data.t_rel_ms = data.t_rel_ms.slice(0, 12)
    const track = prepareClip(data)
    expect(track.truncated).toBe(true)
    expect(track.frames).toHaveLength(12)
    expect(track.impact).toBeUndefined()
    expect(track.confirmation).toBeUndefined()
    expect(prepareClip({ ...data, t_rel_ms: [] }).frames).toEqual([])
  })
  it('recognizes invalid indices and backend-clamped end-of-clip indices', () => {
    const sample = clip()
    expect(prepareClip({ ...sample, impact_index: 900, confirm_index: -1 }).truncated).toBe(true)
    const short = { ...sample, t_rel_ms: sample.t_rel_ms.slice(0, 220), confirm_index: 219 }
    expect(prepareClip(short).confirmation).toBeUndefined()
    const alreadyConfirmed = { ...sample, t_rel_ms: sample.t_rel_ms.slice(0, 300), sample_count: 300, confirm_index: 299 }
    expect(prepareClip(alreadyConfirmed).confirmation).toBeUndefined()
    const confirmedAtEnd = { ...sample, t_rel_ms: sample.t_rel_ms.slice(0, 277), sample_count: 277 }
    expect(prepareClip(confirmedAtEnd).confirmation).toBe(1520)
  })
  it('normalizes quaternion and estimates a horizontal final attitude', () => {
    const track = prepareClip(clip())
    const q = track.frames.at(-1)?.q ?? new Quaternion()
    expect(q.length()).toBeCloseTo(1)
    expect(new Vector3(0, 0, 1).applyQuaternion(q).z).toBeCloseTo(0, 2)
  })
  it('integrates gyro with actual elapsed time and holds orientation in a gap', () => {
    const sample = { ...clip(), t_rel_ms: [0, 25, 250], sample_count: 3, acc_x_g: [2, 2, 2],
      acc_y_g: [0, 0, 0], acc_z_g: [0, 0, 0], gyro_y_dps: [0, 0, 0], gyro_z_dps: [0, 180, 180] }
    const track = prepareClip(sample)
    const orientation = new Quaternion()
    expect(track.frames[1].q.angleTo(new Quaternion())).toBeCloseTo(Math.PI / 40)
    expect(poseAt(track.frames, 10, orientation).gap).toBe(false)
    expect(orientation.angleTo(new Quaternion())).toBeCloseTo(Math.PI / 100)
    expect(poseAt(track.frames, 100, orientation).gap).toBe(true)
    expect(orientation.angleTo(track.frames[1].q)).toBeCloseTo(0)
  })
  it('integrates a known right-handed X turn and restores that pose after reverse seeking', () => {
    const indices = Array.from({ length: 26 }, (_, i) => i)
    const sample = { ...clip(), t_rel_ms: indices.map(i => i * 20), sample_count: indices.length,
      acc_x_g: indices.map(() => 0), acc_y_g: indices.map(() => 0), acc_z_g: indices.map(() => 1),
      gyro_x_dps: indices.map(i => i === 0 ? 0 : 180), gyro_y_dps: indices.map(() => 0), gyro_z_dps: indices.map(() => 0) }
    const track = prepareClip(sample)
    const pose = new Quaternion()
    poseAt(track.frames, 500, pose)
    expect(new Vector3(0, 0, 1).applyQuaternion(pose).distanceTo(new Vector3(0, -1, 0))).toBeLessThan(1e-6)
    poseAt(track.frames, 0, pose)
    expect(pose.angleTo(new Quaternion())).toBeCloseTo(0)
    poseAt(track.frames, 250, pose)
    expect(pose.angleTo(new Quaternion())).toBeCloseTo(Math.PI / 4)
  })
  it('ignores acceleration during a high-g pulse and corrects tilt gradually once stable', () => {
    const indices = Array.from({ length: 60 }, (_, i) => i)
    const transient = (i: number) => i > 0 && i <= 5
    const sample = { ...clip(), t_rel_ms: indices.map(i => i * 20), sample_count: indices.length,
      acc_x_g: indices.map(i => transient(i) ? 2 : 0), acc_y_g: indices.map(() => 0), acc_z_g: indices.map(() => 1),
      gyro_x_dps: indices.map(() => 0), gyro_y_dps: indices.map(i => transient(i) ? 180 : 0), gyro_z_dps: indices.map(() => 0) }
    const track = prepareClip(sample)
    const angle = (i: number) => track.frames[i].q.angleTo(new Quaternion())
    expect(track.gravityReference).toBe(true)
    expect(angle(5)).toBeCloseTo(Math.PI / 10)
    expect(angle(6)).toBeGreaterThan(0.25)
    expect(angle(6)).toBeLessThan(angle(5))
    expect(angle(59)).toBeLessThan(0.04)
  })
  it('skips non-monotonic samples and exposes the next interval as a gap', () => {
    const sample = { ...clip(), t_rel_ms: [0, 20, 10, 40, 60] }
    const track = prepareClip(sample)
    expect(track.frames.map(frame => frame.index)).toEqual([0, 1, 3, 4])
    expect(track.frames[2].gap).toBe(true)
  })
  it('advances a shared clock at selected speed and clamps to the end', () => {
    expect(advanceTime(-400, 100, 0.5, 300)).toBe(-350)
    expect(advanceTime(-400, 100, 2, 300)).toBe(-200)
    expect(advanceTime(250, 100, 2, 300)).toBe(300)
    expect(advanceTime(250, -1, 2, 300)).toBe(250)
  })
})
