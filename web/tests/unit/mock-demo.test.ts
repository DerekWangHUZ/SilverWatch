// @vitest-environment jsdom

import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import { mockFetch } from '../../src/mocks/server'

const runsPath = '/api/v1/demo/runs'
const headers = { Authorization: 'Bearer mock-account-demo' }
let createdRunId: string | undefined

beforeEach(() => localStorage.clear())

afterEach(async () => {
  if (createdRunId) {
    await mockFetch(`${runsPath}/${createdRunId}`, { method: 'DELETE', headers })
    createdRunId = undefined
  }
  localStorage.clear()
})

describe('Mock DemoRunOut contract', () => {
  it('returns the full response when a run is created and queried', async () => {
    const created = await mockFetch(runsPath, {
      method: 'POST', headers, body: JSON.stringify({ scenario_id: 'outage_replay' }),
    })
    expect(created.status).toBe(201)
    const run = await created.json()
    createdRunId = run.run_id
    expect(run).toEqual({
      run_id: expect.any(String), status: 'running', device_id: 'bs-replay01', outbox_pending: 0,
    })

    const status = await mockFetch(`${runsPath}/${run.run_id}`, { method: 'GET', headers })
    expect(status.status).toBe(200)
    expect(await status.json()).toEqual(run)
  })

  it('defaults the pending count when reading a run saved before it was added', async () => {
    const savedRun = { run_id: 'legacy-run', status: 'finished', device_id: 'bs-replay01' }
    localStorage.setItem('silverwatch:mock:fixtures:v2', JSON.stringify({
      cases: [], notices: [], runs: [{ ...savedRun, updatedAt: Date.now() }], points: [], edge: 0, seen: null,
    }))

    const status = await mockFetch(`${runsPath}/${savedRun.run_id}`, { method: 'GET', headers })
    expect(status.status).toBe(200)
    expect(await status.json()).toEqual({ ...savedRun, outbox_pending: 0 })
  })
})
