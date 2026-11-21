import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, bindSession } from '../../src/api/client'
import { sceneClip } from '../../src/mocks/scenes'

const expired = vi.fn()
const fetcher = vi.fn<typeof fetch>()

beforeEach(() => {
  fetcher.mockReset()
  expired.mockReset()
  bindSession(() => 'fixture-token', expired)
  vi.stubGlobal('fetch', fetcher)
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
  bindSession(() => '', () => {})
})

describe('REST client contract', () => {
  it.each([401, 403, 404, 409, 422])('preserves HTTP %d and the server problem detail', async status => {
    fetcher.mockResolvedValue(Response.json({ detail: '测试提示', code: 'FIXTURE_ERROR' }, { status }))
    await expect(api.elders()).rejects.toMatchObject({ status, message: '测试提示', code: 'FIXTURE_ERROR' })
    expect(expired).toHaveBeenCalledTimes(status === 401 ? 1 : 0)
  })

  it('does not invalidate an existing session on a login 401', async () => {
    fetcher.mockResolvedValue(Response.json({}, { status: 401 }))
    await expect(api.login({ username: 'fixture', password: 'fixture' })).rejects.toMatchObject({ status: 401 })
    expect(expired).not.toHaveBeenCalled()
  })

  it('uses the documented path, body and idempotency header', async () => {
    fetcher.mockResolvedValue(Response.json({}))
    await api.action('inc-id/1', { action: 'ack', note: '核实' }, 'fixture-key')
    const [url, options] = fetcher.mock.calls[0]
    expect(url).toBe('/api/v1/incidents/inc-id%2F1/actions')
    expect(options?.method).toBe('POST')
    expect(JSON.parse(String(options?.body))).toEqual({ action: 'ack', note: '核实' })
    expect(new Headers(options?.headers).get('Idempotency-Key')).toBe('fixture-key')
    expect(new Headers(options?.headers).get('Authorization')).toBe('Bearer fixture-token')
  })

  it('separates caller cancellation and network timeout', async () => {
    const timeout = new AbortController()
    vi.spyOn(AbortSignal, 'timeout').mockReturnValue(timeout.signal)
    fetcher.mockImplementation((_url, init) => new Promise<Response>((_resolve, reject) => {
      init?.signal?.addEventListener('abort', () => reject(init.signal?.reason), { once: true })
    }))
    const caller = new AbortController()
    const cancel = api.elders(caller.signal)
    caller.abort()
    await expect(cancel).rejects.toHaveProperty('name', 'AbortError')

    const wait = api.elders()
    timeout.abort(new DOMException('timeout', 'TimeoutError'))
    await expect(wait).rejects.toMatchObject({ status: 0, message: '请求超时，请检查连接后重试' })
    expect(expired).not.toHaveBeenCalled()
  })

  it('rejects a valid clip returned for a different incident', async () => {
    fetcher.mockResolvedValue(Response.json(sceneClip('other', 'event', 'fall_lying')))
    await expect(api.clip('current')).rejects.toThrow('回放片段与当前工单不匹配')
  })
})
