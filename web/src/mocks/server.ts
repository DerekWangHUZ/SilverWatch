import type { Device, Elder, Incident, Notification, Point, Run, Timeline, User } from '../api/model'
import type { components } from '../api/schema'
import type { Push, Wire } from '../api/realtime'
import { actionLabels, availableActions } from '../labels'
import { confirmationAt, delay, getupAt, impactAt, mockAI, peak, point, sceneClip, scenarios } from './scenes'

const DEMO_ELDER = 'eld_demo_01'
const DEMO_DEVICE = 'bs-replay01'
const users: Record<string, User> = {
  caregiver_demo: { user_id: 'mock-caregiver', role: 'caregiver', display_name: '照护员 · 林', bound_elder_ids: [] },
  family_demo: { user_id: 'mock-family-1', role: 'family', display_name: '家属 · 王', bound_elder_ids: [DEMO_ELDER] },
  family_demo2: { user_id: 'mock-family-2', role: 'family', display_name: '家属 · 赵', bound_elder_ids: ['eld_demo_02'] },
  demo: { user_id: 'mock-demo', role: 'demo', display_name: '演示访客', bound_elder_ids: [] },
}
const profiles: Elder[] = [
  { elder_id: DEMO_ELDER, device_id: DEMO_DEVICE, display_name: '张奶奶', age: 78, living_mode: '居家独居', device_online: true, wearable_link: true, current_edge_state: 'idle' },
  { elder_id: 'eld_demo_02', device_id: 'bs-demo02', display_name: '李爷爷', age: 75, living_mode: '家人同住', device_online: true, wearable_link: true, current_edge_state: 'walk' },
  { elder_id: 'eld_demo_03', device_id: 'bs-demo03', display_name: '陈奶奶', age: 81, living_mode: '居家独居', device_online: false, wearable_link: false, current_edge_state: 'idle' },
  { elder_id: 'eld_demo_04', device_id: 'bs-demo04', display_name: '周爷爷', age: 72, living_mode: '家人同住', device_online: true, wearable_link: false, current_edge_state: 'idle' },
]
const timestamp = () => new Date().toISOString()
const storageKey = 'silverwatch:mock:fixtures:v2'
const topicFor = (id: string) => 'elder:' + id
const endpoints = new EventTarget()
const channel = typeof BroadcastChannel === 'function' ? new BroadcastChannel(storageKey) : undefined
channel?.addEventListener('message', event => endpoints.dispatchEvent(new CustomEvent('push', { detail: event.data })))
type Entry = Timeline['entries'][number]
type ActionRecord = components['schemas']['ActionRecordOut']
type Case = Incident & { scenario: string; ai_ready: boolean; entries: Entry[]; keys: Record<string, ActionRecord> }
type MockRun = Run & { updatedAt: number }
interface State { cases: Case[]; notices: Notification[]; runs: MockRun[]; points: Point[]; edge: number; seen: string | null }
const staleRunMs = 10000

function withMockState<T>(callback: () => T): Promise<T> {
  return navigator.locks ? navigator.locks.request(storageKey, callback) : Promise.resolve().then(callback)
}

function baseline(): State {
  const make = (suffix: string, elder: Elder, hours: number, status: string, alarm: string, scenario: string): Case => {
    const ts = new Date(Date.now() - hours * 3600000).toISOString()
    return {
      incident_id: 'SW-' + suffix, elder_id: elder.elder_id, device_id: elder.device_id ?? '', event_id: 'mock-' + suffix,
      source: 'synthetic', care_status: status, edge_status: alarm, peak_acc_g: peak, confirm_latency_ms: delay,
      impact_at: ts, confirmed_at: ts, created_at: ts, updated_at: ts, has_clip: true, scenario,
      ai_ready: true, entries: [{ ts, actor_type: 'edge', event: 'fall.confirmed', summary: '边缘端确认跌倒' },
        { ts, actor_type: 'ai', event: 'incident.ai_ready', summary: '模拟规则解读已生成' }], keys: {},
    }
  }
  const cases = [
    make('1048', profiles[0], 1.5, 'open', 'alarming', 'fall_lying'),
    make('1047', profiles[1], 23, 'dispatched', 'cleared_auto_getup', 'fall_getup'),
    make('1046', profiles[2], 28, 'resolved', 'cleared_auto_getup', 'fall_lying'),
    make('1045', profiles[0], 48, 'resolved', 'cleared_auto_getup', 'fall_getup'),
  ]
  return { cases, notices: cases.map(i => notification(i)), runs: [], points: [], edge: 0, seen: null }
}

function notification(i: Incident): Notification {
  return {
    notification_id: 'notice-' + i.incident_id, incident_id: i.incident_id,
    headline: mockAI.headline, family_notice: mockAI.family_notice, created_at: timestamp(), read_at: null,
  }
}
let initial: State | undefined
function getState(): State {
  const raw = localStorage.getItem(storageKey)
  if (raw) {
    try { return JSON.parse(raw) as State } catch { /* Seed fresh mock data. */ }
  }
  initial ??= baseline()
  return structuredClone(initial)
}
function save(state: State) { localStorage.setItem(storageKey, JSON.stringify(state)) }

function projectRun(run: MockRun): Run {
  return {
    run_id: run.run_id,
    status: run.status,
    device_id: run.device_id,
    // Older mock runs in localStorage predate this field.
    outbox_pending: run.outbox_pending ?? 0,
  }
}

function publish(type: Push['type'], topics: string[], data: Push['data']) {
  for (const topic of topics) {
    const push: Push = { type, topic, ts: timestamp(), data }
    endpoints.dispatchEvent(new CustomEvent('push', { detail: push }))
    channel?.postMessage(push)
  }
}
const alertTopics = (elder: string) => ['incidents', topicFor(elder)]
const tokenFor = (name: string) => 'mock-account-' + name
const profileFor = (token: string) => {
  const prefix = 'mock-account-'
  const name = token.slice(prefix.length)
  return token.startsWith(prefix) && Object.hasOwn(users, name) ? users[name] : undefined
}
const canRead = (user: User, elder: string) => user.role !== 'family' || user.bound_elder_ids.includes(elder)
const getMockSerial = (id: string) => id.slice(-8).toUpperCase()
const findCase = (state: State, id: string) => state.cases.find(i => i.incident_id === id)

function project(i: Case): Incident {
  const { scenario: _scene, ai_ready, entries: _entries, keys: _keys, ...record } = i
  return { ...record, interpretation: ai_ready ? {
    status: mockAI.status, headline: mockAI.headline, severity: mockAI.severity, is_fallback: true,
  } : null }
}
function page<T>(items: T[], query: URLSearchParams, defaultSize = 20) {
  const cursor = Math.max(0, Number(query.get('cursor')) || 0)
  const limit = Math.min(100, Math.max(1, Number(query.get('limit')) || defaultSize))
  return { items: items.slice(cursor, cursor + limit), next_cursor: cursor + limit < items.length ? String(cursor + limit) : null }
}

export function openMockWire(token: string): Wire {
  let active = true
  let topics = new Set<string>()
  const user = profileFor(token)
  const receive = (event: Event) => {
    const push = (event as CustomEvent<Push>).detail
    if (!active || !topics.has(push.topic)) return
    wire.onmessage?.({ data: JSON.stringify(push) })
  }
  const wire: Wire = {
    onopen: null, onmessage: null, onclose: null, onerror: null,
    send(text) {
      if (!user || !active) return
      const command = JSON.parse(text) as { op: string; topics: string[] }
      if (command.op === 'subscribe') {
        topics = new Set(command.topics.flatMap(t => t === 'me:notifications' ? [t + ':' + user.user_id] :
          t.startsWith('elder:') ? canRead(user, t.slice(6)) ? [t] : [] : user.role === 'family' ? [] : [t]))
      }
      const push: Push = { type: command.op === 'ping' ? 'ws.pong' : 'ws.subscribed', topic: 'ws',
        ts: timestamp(), data: command.op === 'ping' ? {} : { topics: [...topics] } }
      queueMicrotask(() => { if (active) wire.onmessage?.({ data: JSON.stringify(push) }) })
    },
    close() { active = false; clearTimeout(connect); endpoints.removeEventListener('push', receive) },
  }
  const connect = setTimeout(() => {
    if (!active) return
    if (!user) { wire.onclose?.({ code: 4401 }); return }
    endpoints.addEventListener('push', receive)
    wire.onopen?.()
  }, 30)
  return wire
}

const timers = new Map<string, ReturnType<typeof setInterval>>()
const stopped = (id: string) => { clearInterval(timers.get(id)); timers.delete(id) }

function startScenario(run: Run, scenario: string, duration: number, speed: number, outage: boolean) {
  const start = Date.now()
  const id = 'SW-' + getMockSerial(run.run_id)
  const eventId = 'mock-event-' + id
  let sent = -100
  let stage = 0
  const isSit = scenario === 'quick_sitdown'
  const topics = alertTopics(DEMO_ELDER)
  const tick = () => {
    const t = Math.min(duration * 1000, (Date.now() - start) * speed)
    const state = getState()
    const current = state.runs.find(r => r.run_id === run.run_id)
    if (current?.status !== 'running') { stopped(run.run_id); return }
    current.updatedAt = Date.now()

    const callbacks: (() => void)[] = []
    const emit = (type: Push['type'], subjects: string[], data: Push['data']) =>
      callbacks.push(() => publish(type, subjects, data))
    const eventTime = (relative: number) => new Date(start + relative / speed).toISOString()
    const outageActive = outage && t >= 3500 && t < 7600
    if (!outageActive) {
      const points: Point[] = []
      if (outage && sent < 7600 && t >= 7600) sent = 7500
      while (sent + 100 <= t) {
        sent += 100
        points.push({ ...point(sent, start, scenario), ts: eventTime(sent) })
      }
      if (points.length) {
        state.points = [...state.points, ...points].slice(-6000)
        state.edge = points.at(-1)?.state ?? 0
        state.seen = points.at(-1)?.ts ?? null
        emit('telemetry.batch', [topicFor(DEMO_ELDER)], { device_id: DEMO_DEVICE, points })
      }

      if (t >= impactAt && stage === 0) {
        stage++
        emit('incident.suspected', topics, { device_id: DEMO_DEVICE, event_id: eventId + '-suspect',
          status: 'pending', impact_acc_g: peak, occurred_at: eventTime(impactAt) })
      }
      if (isSit && t >= impactAt + 830 && stage === 1) {
        stage++
        emit('incident.suspected', topics, { device_id: DEMO_DEVICE, event_id: eventId + '-cancel',
          status: 'cancelled', cancel_reason: 'motion_resumed', occurred_at: eventTime(impactAt + 830) })
      }
      if (!isSit && t >= confirmationAt && stage === 1) {
        stage++
        const ts = eventTime(confirmationAt)
        const incident: Case = {
          incident_id: id, elder_id: DEMO_ELDER, device_id: DEMO_DEVICE, event_id: eventId,
          care_status: 'open', edge_status: 'alarming', source: 'synthetic', peak_acc_g: peak,
          confirm_latency_ms: delay, confirmed_at: ts, impact_at: eventTime(impactAt),
          created_at: timestamp(), updated_at: timestamp(), has_clip: false, scenario,
          ai_ready: false, keys: {}, entries: [
            { ts: eventTime(impactAt), actor_type: 'edge', event: 'fall.suspected', summary: '检测到冲击，进入待确认' },
            { ts, actor_type: 'edge', event: 'fall.confirmed', summary: '边缘端确认跌倒，开启现场告警' },
          ],
        }
        state.cases.unshift(incident)
        emit('incident.created', topics, { ...project(incident), occurred_at: ts })
      }
      const incident = findCase(state, id)
      if (incident && t >= confirmationAt + 500 && !incident.ai_ready) {
        incident.ai_ready = true
        incident.has_clip = true
        incident.entries.push({ ts: timestamp(), actor_type: 'ai', event: 'incident.ai_ready', summary: '模拟规则解读与回放片段已就绪' })
        const notice = notification(incident)
        state.notices.unshift(notice)
        emit('incident.ai_ready', topics, { incident_id: id, is_fallback: true })
        emit('notification.created', ['me:notifications:mock-family-1'], notice)
      }
      if (incident && scenario === 'fall_getup' && t >= getupAt && incident.edge_status === 'alarming') {
        incident.edge_status = 'cleared_auto_getup'
        incident.entries.push({ ts: timestamp(), actor_type: 'edge', event: 'alarm.cleared', summary: '起身后解除现场告警' })
        emit('incident.updated', topics, { incident_id: id, edge_status: incident.edge_status, clear_reason: 'auto_getup' })
      }
    }
    if (t >= duration * 1000) { current.status = 'finished'; stopped(run.run_id) }
    save(state)
    callbacks.forEach(send => send())
  }
  timers.set(run.run_id, setInterval(() => { void withMockState(tick) }, 90))
}

export async function mockFetch(path: string, options: RequestInit): Promise<Response> {
  await new Promise(resolve => setTimeout(resolve, 75))
  return withMockState(() => {
    options.signal?.throwIfAborted()
    return handleMockRequest(path, options)
  })
}

function handleMockRequest(path: string, options: RequestInit): Response {
  const url = new URL(path, 'https://mock.silverwatch.invalid')
  const [, , , first, id = '', ...tail] = url.pathname.split('/').map(decodeURIComponent)
  const route = tail.join('/')
  const query = url.searchParams
  const method = options.method
  const body = typeof options.body === 'string' ? JSON.parse(options.body) as Record<string, unknown> : {}
  const response = (data?: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(data), {
    status, headers: { 'Content-Type': 'application/json' },
  })
  const error = (status: number, detail: string) => response({ detail }, status)
  const headers = new Headers(options.headers)
  const user = profileFor((headers.get('Authorization') ?? '').replace(/^Bearer /, ''))

  if (first === 'auth' && id === 'login' && method === 'POST') {
    const username = String(body.username ?? '')
    const profile = Object.hasOwn(users, username) ? users[username] : undefined
    return profile && body.password === 'demo1234'
      ? response({ user: profile, access_token: tokenFor(username), token_type: 'bearer', expires_in: 86400 })
      : error(401, '账号或密码错误')
  }
  if (!user) return error(401, '登录凭据无效或会话已过期')

  const state = getState()
  const cases = state.cases.filter(i => canRead(user, i.elder_id))
  const network = profiles.filter(p => canRead(user, p.elder_id)).map(profile => ({
    ...profile,
    current_edge_state: profile.elder_id === DEMO_ELDER && state.seen
      ? ['idle', 'walk', 'fall_pending', 'fall_confirmed'][state.edge] : profile.current_edge_state,
    last_seen_at: profile.device_online ? profile.elder_id === DEMO_ELDER ? state.seen ?? timestamp() : timestamp() : null,
    active_incident_id: cases.find(i => i.elder_id === profile.elder_id && ['open', 'acknowledged', 'dispatched'].includes(i.care_status))?.incident_id,
  }))
  if (first === 'me' && !id) return response(user)
  if (first === 'elders') {
    if (!id) return response({ items: network })
    const person = network.find(p => p.elder_id === id)
    if (!person) return error(404, '档案不存在或未绑定')
    if (route === 'report') {
      const elderCases = state.cases.filter(i => i.elder_id === id)
      const fallCount = elderCases.length
      const today = new Date()
      const start = new Date(today.getTime() - 6 * 86400000)
      const date = (value: Date) => value.toISOString().slice(0, 10)
      return response({
        report_id: 'mock-report-' + id,
        elder_id: id,
        period_key: `${date(start)}_${date(today)}`,
        period_start: date(start),
        period_end: date(today),
        status: 'fallback',
        content: {
          summary: fallCount
            ? `近 7 天确认跌倒 ${fallCount} 次，活动趋势总体平稳，建议尽快回访核实。`
            : '近 7 天未记录跌倒或未确认冲击，活动趋势总体平稳。',
          risk_level: fallCount ? 'medium' : 'low',
          fall_count: fallCount,
          near_miss_count: 0,
          activity_trend: 'stable',
          recommendations: fallCount
            ? ['回访近期跌倒工单，确认受伤情况与处置闭环', '检查地面防滑与夜间照明']
            : ['保持规律作息与每日活动', '继续观察步态和活动变化'],
          family_summary: fallCount
            ? '本周记录到跌倒事件，照护人员会逐条回访确认，请保持电话畅通。'
            : '本周整体平稳，请继续保持日常问候与规律活动。',
          model_meta: { provider: 'rule_based_fallback', is_fallback: true },
        },
        created_at: timestamp(),
      })
    }
    if (route !== 'telemetry') return response(person)
    const from = Date.parse(query.get('from') ?? '') || -Infinity
    const to = Date.parse(query.get('to') ?? '') || Infinity
    return response({ items: id === DEMO_ELDER ? state.points.filter(p => Date.parse(p.ts) >= from && Date.parse(p.ts) <= to) : [] })
  }
  if (first === 'devices') {
    const devices: Device[] = network.map(p => ({
      device_id: p.device_id ?? '', elder_id: p.elder_id, online: p.device_online,
      wearable_link: p.wearable_link, current_edge_state: p.current_edge_state,
      oled_ok: true, sd_ok: true, csi_mode: 'stub', fw_version: 'mock',
      frames_ok: p.device_online ? 50 : 0, frames_bad: 0,
    }))
    if (!id) return response({ items: devices })
    const device = devices.find(d => d.device_id === id)
    return device ? response({ ...device, last_heartbeat_at: network.find(p => p.device_id === id)?.last_seen_at }) : error(404, '设备不存在')
  }
  if (first === 'incidents') {
    if (!id) return response(page(cases.filter(i => ['care_status', 'elder_id', 'source'].every(key =>
      !query.has(key) || i[key as 'care_status' | 'elder_id' | 'source'] === query.get(key))).map(project), query))
    const incident = cases.find(i => i.incident_id === id)
    if (!incident) return error(404, '工单不存在或未绑定')
    if (!route) return response(project(incident))
    if (route === 'timeline') return response({ incident_id: id, entries: incident.entries, metrics: { edge_confirm_latency_ms: delay } })
    if (route === 'clip') return incident.has_clip ? response(sceneClip(id, incident.event_id, incident.scenario)) : error(404, '回放片段尚未上传')
    if (route === 'interpretation') return incident.ai_ready ? response(mockAI) : error(404, '解读尚未生成')
    if (route === 'interpretation/regenerate' && user.role !== 'family') {
      incident.ai_ready = false
      save(state)
      setTimeout(() => { void withMockState(() => {
        const next = getState()
        const item = findCase(next, id)
        if (!item) return
        item.ai_ready = true
        save(next)
        publish('incident.ai_ready', alertTopics(item.elder_id), { incident_id: id })
      }) }, 900)
      return response({ incident_id: id, status: 'regenerate_queued' }, 202)
    }
    if (route === 'actions' && method === 'POST') {
      if (user.role !== 'caregiver') return error(403, '仅照护人员可处理工单')
      const key = headers.get('Idempotency-Key') ?? ''
      const actionResult = (action_record: ActionRecord): components['schemas']['ActionResponse'] => ({
        incident_id: id, care_status: incident.care_status, edge_status: incident.edge_status, action_record,
      })
      if (key && Object.hasOwn(incident.keys, key)) return response(actionResult(incident.keys[key]))
      const action = body.action as keyof typeof actionLabels
      const note = body.note ?? ''
      if (typeof note !== 'string' || note.length > 2000) return error(422, '处置备注无效')
      const allowed: readonly string[] = availableActions[incident.care_status as keyof typeof availableActions] ?? []
      if (!allowed.includes(action)) return error(409, '当前处置状态不支持此操作')
      incident.care_status = { ack: 'acknowledged', dispatch: 'dispatched', resolve: 'resolved', mark_false_alarm: 'false_alarm' }[action]
      incident.updated_at = timestamp()
      const record: ActionRecord = {
        action_id: crypto.randomUUID(), action, actor_name: user.display_name, note, created_at: incident.updated_at,
      }
      if (key) incident.keys[key] = record
      incident.entries.push({ ts: incident.updated_at, actor_type: 'human', event: action,
        summary: user.display_name + ' · ' + actionLabels[action] + (note ? ' · ' + note : '') })
      save(state)
      publish('incident.updated', alertTopics(incident.elder_id), { incident_id: id })
      return response(actionResult(record))
    }
  }
  if (first === 'me' && id === 'notifications') {
    const notices = state.notices.filter(n => cases.some(i => i.incident_id === n.incident_id) && user.role === 'family')
    if (!route) return response(page(notices.filter(n => query.get('unread_only') !== 'true' || !n.read_at), query))
    const match = notices.find(n => route === n.notification_id + '/read')
    if (match && method === 'POST') {
      match.read_at ??= timestamp()
      save(state)
      publish('notification.created', ['me:notifications:' + user.user_id], { notification_id: match.notification_id })
      return response(undefined, 204)
    }
  }
  if (first === 'demo' && id === 'scenarios') return response({ items: scenarios })
  if (first === 'demo' && id === 'runs') {
    if (user.role === 'family') return error(403, '此账号无演示控制权限')
    if (method === 'POST' && !route) {
      if (state.runs.some(r => r.status === 'running' && Date.now() - r.updatedAt < staleRunMs)) {
        return error(409, '已有演示任务在运行')
      }
      const scenario = scenarios.find(s => s.scenario_id === body.scenario_id)
      if (!scenario) return error(404, '场景不存在')
      const run: MockRun = {
        run_id: crypto.randomUUID(), status: 'running', device_id: DEMO_DEVICE, outbox_pending: 0, updatedAt: Date.now(),
      }
      state.runs = [run, ...state.runs.filter(item => item.status !== 'running')].slice(0, 30)
      save(state)
      const speed = Math.max(0.25, Math.min(20, Number(body.speed) || 1))
      startScenario(run, scenario.scenario_id, scenario.duration_s, speed, !!body.simulate_outage || scenario.scenario_id === 'outage_replay')
      return response(projectRun(run), 201)
    }
    const run = state.runs.find(r => r.run_id === route)
    if (!run) return error(404, '演示任务不存在')
    if (run.status === 'running' && Date.now() - run.updatedAt >= staleRunMs) {
      run.status = 'failed'
      save(state)
    }
    if (method === 'DELETE') {
      if (run.status === 'running') run.status = 'cancelled'
      stopped(route)
      save(state)
      return response(undefined, 204)
    }
    return response(projectRun(run))
  }
  return error(404, '模拟接口无此资源')
}
