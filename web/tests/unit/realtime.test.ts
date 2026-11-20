import { afterEach, describe, expect, it, vi } from 'vitest'
import { parsePush, Realtime, type RealtimeOptions, type Wire } from '../../src/api/realtime'
import { mergePoints } from '../../src/composables/telemetry'
import { point } from '../../src/mocks/scenes'

function wire(): Wire {
  return { onopen: null, onmessage: null, onclose: null, onerror: null, send: vi.fn(), close: vi.fn() }
}
const ts = '2026-11-20T15:00:00Z'
const push = (type: string, data: object, topic = 'incidents') => ({ data: JSON.stringify({ type, topic, ts, data }) })
function setup(overrides: Partial<RealtimeOptions> = {}) {
  const factory = vi.fn(async () => wire())
  const options: RealtimeOptions = {
    open: factory, topics: () => ['incidents', 'incidents'], snapshot: vi.fn(async () => {}),
    receive: vi.fn(), state: vi.fn(), expired: vi.fn(), ...overrides,
  }
  return { realtime: new Realtime(options), factory, options }
}
afterEach(() => vi.useRealTimers())

describe('websocket consistency', () => {
  it('buffers before ACK and applies pushes after both REST snapshots', async () => {
    const { realtime, factory, options } = setup()
    realtime.start()
    const socket = await factory.mock.results[0].value
    await socket.onopen?.()
    expect(options.snapshot).toHaveBeenCalledTimes(1)
    expect(socket.send).toHaveBeenCalledExactlyOnceWith('{"op":"subscribe","topics":["incidents"]}')
    socket.onmessage?.(push('incident.updated', { incident_id: '01', edge_status: 'cleared_auto_getup' }))
    expect(options.receive).not.toHaveBeenCalled()
    await socket.onmessage?.(push('ws.subscribed', { topics: ['incidents'] }, 'ws'))
    expect(options.snapshot).toHaveBeenCalledTimes(2)
    expect(options.receive).toHaveBeenCalledTimes(1)
    expect(options.state).toHaveBeenLastCalledWith('online')
    socket.onmessage?.(push('incident.updated', { incident_id: '01', edge_status: 'cleared_auto_getup' }, 'elder:01'))
    expect(options.receive).toHaveBeenCalledTimes(1)
    realtime.stop()
    expect(socket.close).toHaveBeenCalled()
    expect(socket.onmessage).toBeNull()
  })
  it('reconnects with fresh snapshots and stops on auth close', async () => {
    vi.useFakeTimers()
    const { realtime, factory, options } = setup()
    realtime.start()
    const first = await factory.mock.results[0].value
    await first.onopen?.()
    first.onclose?.({ code: 1006 })
    expect(options.state).toHaveBeenLastCalledWith('retrying')
    await vi.advanceTimersByTimeAsync(1200)
    const second = await factory.mock.results[1].value
    await second.onopen?.()
    await second.onmessage?.(push('ws.subscribed', { topics: ['incidents'] }, 'ws'))
    expect(options.snapshot).toHaveBeenCalledTimes(3)
    second.onclose?.({ code: 4401 })
    expect(options.expired).toHaveBeenCalledOnce()
    await vi.advanceTimersByTimeAsync(35000)
    expect(factory).toHaveBeenCalledTimes(2)
  })
  it('uses pong to keep the connection alive and cancels retry after heartbeat timeout', async () => {
    vi.useFakeTimers()
    const { realtime, factory, options } = setup()
    realtime.start()
    const socket = await factory.mock.results[0].value
    await socket.onopen?.()
    await socket.onmessage?.(push('ws.subscribed', { topics: ['incidents'] }, 'ws'))
    await vi.advanceTimersByTimeAsync(15000)
    expect(socket.send).toHaveBeenLastCalledWith('{"op":"ping"}')
    await socket.onmessage?.(push('ws.pong', {}, 'ws'))
    await vi.advanceTimersByTimeAsync(30000)
    expect(options.state).toHaveBeenLastCalledWith('online')
    await vi.advanceTimersByTimeAsync(15000)
    expect(options.state).toHaveBeenLastCalledWith('retrying')
    realtime.stop()
    await vi.advanceTimersByTimeAsync(30000)
    expect(factory).toHaveBeenCalledTimes(1)
  })
  it('ignores invalid data and accepts explicitly cancelled suspicions', () => {
    expect(parsePush('invalid')).toBeUndefined()
    expect(parsePush(push('telemetry.batch', { points: [{ ts }] }).data)).toBeUndefined()
    expect(parsePush(push('incident.suspected', { event_id: '01', device_id: '02', status: 'cancelled', occurred_at: ts }).data)?.data.status).toBe('cancelled')
  })
  it('merges late samples and overlapping REST or WS batches', () => {
    const base = 1700000000000
    const p1 = point(0, base, 'fall_lying'), p2 = point(100, base, 'fall_lying'), p3 = point(200, base, 'fall_lying')
    expect(mergePoints([p1, p3], [p2, p1])).toEqual([p1, p2, p3])
    expect(mergePoints([p1, p3], [p2], 2)).toEqual([p2, p3])
  })
})
