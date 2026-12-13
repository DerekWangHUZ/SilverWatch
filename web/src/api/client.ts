import type { paths } from './schema'
import type { Credentials, IncidentFilters } from './model'
import { isRecord, parseClip } from './model'
import { apiBase, mockMode } from './config'

type Endpoint = keyof paths
type Method<P extends Endpoint> = { [K in 'get' | 'post' | 'patch' | 'delete']:
  K extends keyof paths[P] ? NonNullable<paths[P][K]> extends never ? never : K : never
}['get' | 'post' | 'patch' | 'delete']
type JsonResponse<T> = T extends { content: { 'application/json': infer R } } ? R : void
type Result<P extends Endpoint, M extends Method<P>> =
  M extends keyof paths[P] ? NonNullable<paths[P][M]> extends { responses: infer R }
    ? JsonResponse<R[Extract<keyof R, 200 | 201 | 202 | 204>]> : never : never
type Body<P extends Endpoint, M extends Method<P>> =
  M extends keyof paths[P] ? NonNullable<paths[P][M]> extends {
    requestBody: { content: { 'application/json': infer B } }
  } ? B : never : never

export const errorLabels: Record<number, string> = {
  401: '登录凭据无效或会话已过期', 403: '当前账号无权访问该数据',
  404: '数据尚未生成或不存在', 409: '状态已变化或服务繁忙', 422: '请求参数校验失败',
}

export class ApiError extends Error {
  constructor(readonly status: number, message: string, readonly code?: string) {
    super(message)
  }
}

interface Options {
  path?: Record<string, string>
  query?: Record<string, string | number | boolean | null | undefined>
  headers?: Record<string, string>
  signal?: AbortSignal
}

let getToken = () => ''
let onUnauthorized = () => {}
export function bindSession(token: () => string, unauthorized: () => void) {
  getToken = token
  onUnauthorized = unauthorized
}

async function request<P extends Endpoint, M extends Method<P>>(
  route: P, method: M, options: Options = {}, body?: Body<P, M>,
): Promise<Result<P, M>> {
  const path = route.replace(/\{([^}]+)\}/g, (_, key: string) => encodeURIComponent(options.path?.[key] ?? ''))
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(options.query ?? {})) {
    if (value != null && value !== '') query.set(key, String(value))
  }
  const suffix = query.size ? '?' + query : ''
  const token = getToken()
  const timeout = AbortSignal.timeout(12000)
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout
  const headers = new Headers(options.headers)
  if (token) headers.set('Authorization', 'Bearer ' + token)
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  const init: RequestInit = { method: method.toUpperCase(), headers, body: JSON.stringify(body), signal }
  try {
    const response = mockMode
      ? await (await import('../mocks/server')).mockFetch(path + suffix, init)
      : await fetch(apiBase + path + suffix, init)
    if (!response.ok) {
      const problem: unknown = await response.json().catch(() => null)
      if (response.status === 401 && token && token === getToken() && route !== '/api/v1/auth/login') onUnauthorized()
      const detail = isRecord(problem) && typeof problem.detail === 'string' ? problem.detail : undefined
      const code = isRecord(problem) && typeof problem.code === 'string' ? problem.code : undefined
      throw new ApiError(response.status, detail || errorLabels[response.status] || '服务暂时不可用', code)
    }
    return (response.status === 204 ? undefined : await response.json()) as Result<P, M>
  } catch (error) {
    if (options.signal?.aborted) throw options.signal.reason
    if (timeout.aborted) throw new ApiError(0, '请求超时，请检查连接后重试')
    if (error instanceof ApiError) throw error
    throw new ApiError(0, '无法读取服务响应，请检查网络后重试')
  }
}

const elderPath = (elder_id: string) => ({ elder_id })
const incidentPath = (incident_id: string) => ({ incident_id })

export const api = {
  login: (body: Credentials) => request('/api/v1/auth/login', 'post', {}, body),
  me: (signal?: AbortSignal) => request('/api/v1/me', 'get', { signal }),
  wsTicket: (signal?: AbortSignal) => request('/api/v1/ws/ticket', 'post', { signal }),
  elders: (signal?: AbortSignal) => request('/api/v1/elders', 'get', { signal }),
  elder: (id: string, signal?: AbortSignal) => request('/api/v1/elders/{elder_id}', 'get', { path: elderPath(id), signal }),
  updateProfile: (id: string, body: Body<'/api/v1/elders/{elder_id}/profile', 'patch'>, signal?: AbortSignal) =>
    request('/api/v1/elders/{elder_id}/profile', 'patch', { path: elderPath(id), signal }, body),
  knowledge: (kb_id: string, signal?: AbortSignal) =>
    request('/api/v1/knowledge/{kb_id}', 'get', { path: { kb_id }, signal }),
  risk: (id: string, signal?: AbortSignal) =>
    request('/api/v1/elders/{elder_id}/risk', 'get', { path: elderPath(id), signal }),
  evaluateRisk: (id: string, signal?: AbortSignal) =>
    request('/api/v1/elders/{elder_id}/risk/evaluate', 'post', { path: elderPath(id), signal }),
  riskAlerts: (query: { status?: string; elder_id?: string; limit?: number } = {}, signal?: AbortSignal) =>
    request('/api/v1/risk-alerts', 'get', { query, signal }),
  ackRiskAlert: (alert_id: string, body: Body<'/api/v1/risk-alerts/{alert_id}/ack', 'post'>, signal?: AbortSignal) =>
    request('/api/v1/risk-alerts/{alert_id}/ack', 'post', { path: { alert_id }, signal }, body),
  seedPrecursor: (elder_id = 'eld_demo_01', signal?: AbortSignal) =>
    request('/api/v1/demo/precursor-seed', 'post', { query: { elder_id }, signal }),
  copilotHistory: (id: string, incident_id?: string, signal?: AbortSignal) =>
    request('/api/v1/elders/{elder_id}/copilot/history', 'get', { path: elderPath(id), query: { incident_id }, signal }),
  copilotChat: (id: string, body: Body<'/api/v1/elders/{elder_id}/copilot/chat', 'post'>, signal?: AbortSignal) =>
    request('/api/v1/elders/{elder_id}/copilot/chat', 'post', { path: elderPath(id), signal }, body),
  copilotDraft: (id: string, body: Body<'/api/v1/elders/{elder_id}/copilot/draft', 'post'>, signal?: AbortSignal) =>
    request('/api/v1/elders/{elder_id}/copilot/draft', 'post', { path: elderPath(id), signal }, body),
  report: (id: string, signal?: AbortSignal, refresh = false) =>
    request('/api/v1/elders/{elder_id}/report', 'get', { path: elderPath(id), query: { period: 'last_7d', refresh }, signal }),
  devices: (signal?: AbortSignal) => request('/api/v1/devices', 'get', { signal }),
  device: (device_id: string, signal?: AbortSignal) => request('/api/v1/devices/{device_id}', 'get', { path: { device_id }, signal }),
  telemetry: (id: string, from: string, signal?: AbortSignal, to?: string) =>
    request('/api/v1/elders/{elder_id}/telemetry', 'get', { path: elderPath(id), query: { from, to, limit: 6000 }, signal }),
  incidents: (query: IncidentFilters = {}, signal?: AbortSignal) => request('/api/v1/incidents', 'get', { query, signal }),
  incident: (id: string, signal?: AbortSignal) => request('/api/v1/incidents/{incident_id}', 'get', { path: incidentPath(id), signal }),
  timeline: (id: string, signal?: AbortSignal) => request('/api/v1/incidents/{incident_id}/timeline', 'get', { path: incidentPath(id), signal }),
  interpretation: (id: string, signal?: AbortSignal) => request('/api/v1/incidents/{incident_id}/interpretation', 'get', { path: incidentPath(id), signal }),
  regenerate: (id: string, signal?: AbortSignal) => request('/api/v1/incidents/{incident_id}/interpretation/regenerate', 'post', { path: incidentPath(id), signal }),
  clip: async (id: string, signal?: AbortSignal) => {
    const clip = parseClip(await request(
      '/api/v1/incidents/{incident_id}/clip', 'get', { path: incidentPath(id), signal }))
    if (clip.incident_id !== id) throw new Error('回放片段与当前工单不匹配')
    return clip
  },
  action: (id: string, body: Body<'/api/v1/incidents/{incident_id}/actions', 'post'>, key: string, signal?: AbortSignal) =>
    request('/api/v1/incidents/{incident_id}/actions', 'post', {
      path: incidentPath(id), headers: { 'Idempotency-Key': key }, signal,
    }, body),
  notifications: (cursor = 0, unread_only = false, signal?: AbortSignal) =>
    request('/api/v1/me/notifications', 'get', { query: { cursor, unread_only }, signal }),
  read: (notification_id: string, signal?: AbortSignal) =>
    request('/api/v1/me/notifications/{notification_id}/read', 'post', { path: { notification_id }, signal }),
  scenarios: (signal?: AbortSignal) => request('/api/v1/demo/scenarios', 'get', { signal }),
  startRun: (body: Body<'/api/v1/demo/runs', 'post'>) => request('/api/v1/demo/runs', 'post', {}, body),
  run: (run_id: string, signal?: AbortSignal) => request('/api/v1/demo/runs/{run_id}', 'get', { path: { run_id }, signal }),
  stopRun: (run_id: string) => request('/api/v1/demo/runs/{run_id}', 'delete', { path: { run_id } }),
}

export const errorText = (error: unknown) => error instanceof Error ? error.message : '暂时无法完成请求'
