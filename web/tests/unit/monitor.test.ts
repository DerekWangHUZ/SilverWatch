import { effectScope, shallowReactive } from 'vue'
import { expect, it, vi } from 'vitest'
import { isIncidentPush, monitor } from '../../src/composables/monitor'
import type { useLive } from '../../src/stores/live'

let live: Pick<ReturnType<typeof useLive>, 'message' | 'listen'>
vi.mock('../../src/stores/live', () => ({ useLive: () => live }))

it('handles relevant pushes within a buffered burst and cancels work at unmount', async () => {
  vi.useFakeTimers()
  const unsubscribe = vi.fn()
  live = shallowReactive({ message: undefined, listen: () => unsubscribe })
  const refresh = vi.fn(async () => {})
  const scope = effectScope()
  try {
    scope.run(() => monitor('incidents-test', [], refresh, isIncidentPush))
    const ts = '2026-11-21T00:00:00.000Z'
    live.message = { type: 'incident.updated', topic: 'incidents', data: { incident_id: 'inc-test' }, ts }
    live.message = { type: 'telemetry.batch', topic: 'elder:test', data: {}, ts }
    await vi.advanceTimersByTimeAsync(180)
    expect(refresh).toHaveBeenCalledTimes(2)

    live.message = { type: 'incident.updated', topic: 'incidents', data: { incident_id: 'inc-test' }, ts }
    scope.stop()
    await vi.advanceTimersByTimeAsync(180)
    expect(refresh).toHaveBeenCalledTimes(2)
    expect(unsubscribe).toHaveBeenCalledOnce()
  } finally {
    scope.stop()
    vi.useRealTimers()
  }
})
