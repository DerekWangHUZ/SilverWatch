import type {
  CopilotChatResponse, CopilotDraftResponse, CopilotHistoryItem,
  Device, Elder, ElderHealthProfile, Incident, KnowledgeCard, Notification, Point, ProactiveAlert, Run, Timeline, User,
} from '../api/model'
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
  {
    elder_id: DEMO_ELDER, device_id: DEMO_DEVICE, display_name: '张奶奶', age: 78, living_mode: '居家独居',
    device_online: true, wearable_link: true, current_edge_state: 'idle',
    health_profile: {
      chronic_conditions: ['骨质疏松', '高血压'],
      mobility_aid: '单手拐杖',
      fall_history_90d: 1,
      home_hazards: ['夜间走廊无感应灯', '卫生间无扶手'],
      care_notes: '服用降压药，晨起及夜间起夜易头晕',
      emergency_contact_hint: '子女同城约 20 分钟可达',
    },
  },
  {
    elder_id: 'eld_demo_02', device_id: 'bs-demo02', display_name: '李爷爷', age: 75, living_mode: '家人同住',
    device_online: true, wearable_link: true, current_edge_state: 'walk',
    health_profile: {
      chronic_conditions: ['体位性低血压', '轻度步态迟缓'],
      mobility_aid: '无',
      fall_history_90d: 0,
      home_hazards: ['卧室门槛偏高', '浴室地面易湿滑'],
      care_notes: '起身过快易眼前发黑',
      emergency_contact_hint: '社区网格员 10 分钟内可上门',
    },
  },
  {
    elder_id: 'eld_demo_03', device_id: 'bs-demo03', display_name: '陈奶奶', age: 81, living_mode: '居家独居',
    device_online: false, wearable_link: false, current_edge_state: 'idle',
    health_profile: { chronic_conditions: ['骨质疏松'], mobility_aid: '助行器', fall_history_90d: 0, home_hazards: [], care_notes: '', emergency_contact_hint: '' },
  },
  {
    elder_id: 'eld_demo_04', device_id: 'bs-demo04', display_name: '周爷爷', age: 72, living_mode: '家人同住',
    device_online: true, wearable_link: false, current_edge_state: 'idle',
    health_profile: { chronic_conditions: [], mobility_aid: '无', fall_history_90d: 0, home_hazards: [], care_notes: '', emergency_contact_hint: '' },
  },
]
const mockKbCards: Record<string, KnowledgeCard> = {
  kb_emg_01: {
    kb_id: 'kb_emg_01', category: 'emergency_triage', title: '骨质疏松或高龄疑似髋部骨折禁止盲目搬动',
    tags: ['骨质疏松', '独居'], source: '《中国老年人跌倒干预技术指南》',
    summary: '合并骨质疏松的高龄老人跌倒后若持续静止或主诉髋部疼痛，切勿强行搀扶坐起或搬动，以免造成骨折移位，应原地保暖并呼叫 120 专业转运。',
  },
  kb_emg_02: {
    kb_id: 'kb_emg_02', category: 'emergency_triage', title: '二次撞击或头部回弹需重点排查延迟性颅内出血',
    tags: ['二次磕碰'], source: '中华护理学会《老年患者跌倒防控与应急处理共识》',
    summary: '波形出现主冲击后二次回弹/磕碰时，即使当时意识清醒，仍需在 24–72 小时内密切观察头痛、呕吐或嗜睡等迟发症状。',
  },
  kb_pre_01: {
    kb_id: 'kb_pre_01', category: 'proactive_prevention', title: '夜间频繁离床异常的健康排查与照护干预',
    tags: ['夜间活动异常'], source: '老年综合评估（CGA）共识',
    summary: '10 Hz 遥测发现夜间活动段数较个人基线显著升高，建议排查起夜原因并加装走廊红外感应低位夜灯。',
  },
}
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
interface State {
  cases: Case[]; notices: Notification[]; runs: MockRun[]; points: Point[]; edge: number; seen: string | null
  profilesMap: Record<string, ElderHealthProfile>
  riskAlerts: ProactiveAlert[]
  copilotHistories: Record<string, CopilotHistoryItem[]>
}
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
  const riskAlerts: ProactiveAlert[] = [
    {
      alert_id: 'rsk-mock-01',
      elder_id: DEMO_ELDER,
      risk_score: 68,
      risk_level: 'high',
      status: 'active',
      window_mode: 'rolling_7d',
      signals: [
        { code: 'nocturnal_activity_anomaly', label: '夜间离床/活动异常', severity: 'high', baseline_value: '4%（0 段）', recent_value: '18%（3 段）', delta_label: '+180%', detail: '夜间（22:00–06:00）活动段数明显高于个人基线。' },
        { code: 'near_miss_surge', label: '险情（踉跄）频次上升', severity: 'medium', baseline_value: '前 4 日 0 次', recent_value: '近 72h 2 次', delta_label: '近 3 天 2 次未确认冲击', detail: '连续出现未确认跌倒险情冲击。' },
      ],
      summary: '10 Hz 遥测基线对比识别到夜间活动异常与险情频次上升（综合评分 68/100），建议在跌倒发生前优先排查夜灯与起夜诱因。',
      recommendations: ['排查夜间起夜原因，加装走廊感应夜灯', '复核卫生间防滑垫与 L 型扶手'],
      family_tip: '系统监测到家人近期夜间起身增多，尚未发生跌倒。建议关注夜间照明与防滑。',
      knowledge_citations: [{ kb_id: 'kb_pre_01', title: mockKbCards.kb_pre_01.title, category: 'proactive_prevention', source: mockKbCards.kb_pre_01.source }],
      metrics: {},
      model_meta: { provider: 'mock_rule_template', rag_mode: 'local_bm25', latency_ms: 14, is_fallback: true },
      ack_by: '', ack_note: '', ack_at: null, created_at: timestamp(),
    },
  ]
  return { cases, notices: cases.map(i => notification(i)), runs: [], points: [], edge: 0, seen: null, profilesMap: {}, riskAlerts, copilotHistories: {} }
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
    try {
      const parsed = JSON.parse(raw) as Partial<State>
      initial ??= baseline()
      return {
        ...structuredClone(initial),
        ...parsed,
        profilesMap: parsed.profilesMap ?? {},
        riskAlerts: parsed.riskAlerts ?? structuredClone(initial.riskAlerts),
        copilotHistories: parsed.copilotHistories ?? {},
      }
    } catch { /* Seed fresh mock data. */ }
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
  const network = profiles.filter(p => canRead(user, p.elder_id)).map(profile => {
    const customProfile = state.profilesMap?.[profile.elder_id] ?? profile.health_profile
    const safeProfile = customProfile && user.role === 'family' ? { ...customProfile, care_notes: '' } : customProfile
    return {
      ...profile,
      health_profile: safeProfile,
      current_edge_state: profile.elder_id === DEMO_ELDER && state.seen
        ? ['idle', 'walk', 'fall_pending', 'fall_confirmed'][state.edge] : profile.current_edge_state,
      last_seen_at: profile.device_online ? profile.elder_id === DEMO_ELDER ? state.seen ?? timestamp() : timestamp() : null,
      active_incident_id: cases.find(i => i.elder_id === profile.elder_id && ['open', 'acknowledged', 'dispatched'].includes(i.care_status))?.incident_id,
    }
  })
  if (first === 'me' && !id) return response(user)
  if (first === 'knowledge' && id) {
    return Object.hasOwn(mockKbCards, id) ? response(mockKbCards[id]) : error(404, '护理知识条目不存在')
  }
  if (first === 'risk-alerts') {
    if (!id) {
      const statusFilter = query.get('status')
      const items = (state.riskAlerts ?? [])
        .filter(a => canRead(user, a.elder_id) && (!statusFilter || a.status === statusFilter))
        .map(a => user.role === 'family' ? { ...a, ack_note: '' } : a)
      return response({ items })
    }
    if (route === 'ack' && method === 'POST') {
      if (user.role !== 'caregiver') return error(403, '仅照护员可确认前兆预警')
      const alert = (state.riskAlerts ?? []).find(a => a.alert_id === id)
      if (!alert) return error(404, '前兆预警不存在')
      alert.status = body.action === 'dismiss' ? 'dismissed' : 'acknowledged'
      alert.ack_by = user.display_name
      alert.ack_note = String(body.note ?? '')
      alert.ack_at = timestamp()
      save(state)
      return response(alert)
    }
  }
  if (first === 'elders') {
    if (!id) return response({ items: network })
    const person = network.find(p => p.elder_id === id)
    if (!person) return error(404, '档案不存在或未绑定')
    if (route === 'profile' && method === 'PATCH') {
      if (user.role !== 'caregiver') return error(403, '仅照护员可编辑画像')
      state.profilesMap ??= {}
      state.profilesMap[id] = body as unknown as ElderHealthProfile
      save(state)
      return response(state.profilesMap[id])
    }
    if (route === 'risk') {
      const existing = (state.riskAlerts ?? []).find(a => a.elder_id === id)
      if (existing) return response(user.role === 'family' ? { ...existing, ack_note: '' } : existing)
      return response({
        alert_id: 'rsk-mock-' + id, elder_id: id, risk_score: 10, risk_level: 'low', status: 'acknowledged',
        window_mode: 'rolling_7d', signals: [], summary: '近 7 天 10 Hz 日常遥测节律总体平稳。',
        recommendations: ['保持规律作息与每日活动'], family_tip: '近期作息总体平稳。',
        knowledge_citations: [], metrics: {}, model_meta: { is_fallback: true, rag_mode: 'local_bm25', latency_ms: 8 },
        ack_by: '', ack_note: '', ack_at: null, created_at: timestamp(),
      })
    }
    if (route === 'risk/evaluate' && method === 'POST') {
      const existing = (state.riskAlerts ?? []).find(a => a.elder_id === id)
      return response(existing ?? {
        alert_id: 'rsk-mock-' + id, elder_id: id, risk_score: 12, risk_level: 'low', status: 'acknowledged',
        window_mode: 'rolling_7d', signals: [], summary: '近 7 天 10 Hz 日常遥测节律总体平稳。',
        recommendations: ['保持规律作息与每日活动'], family_tip: '近期作息总体平稳。',
        knowledge_citations: [], metrics: {}, model_meta: { is_fallback: true, rag_mode: 'local_bm25', latency_ms: 10 },
        ack_by: '', ack_note: '', ack_at: null, created_at: timestamp(),
      })
    }
    if (route === 'copilot/history') {
      const key = `${id}:${query.get('incident_id') ?? 'general'}:${user.user_id}`
      return response({ elder_id: id, incident_id: query.get('incident_id'), items: state.copilotHistories?.[key] ?? [] })
    }
    if (route === 'copilot/chat' && method === 'POST') {
      const q = String(body.question ?? '')
      const incId = typeof body.incident_id === 'string' ? body.incident_id : null
      const key = `${id}:${incId ?? 'general'}:${user.user_id}`
      state.copilotHistories ??= {}
      state.copilotHistories[key] ??= []
      const now = timestamp()
      state.copilotHistories[key].push({ message_id: crypto.randomUUID(), role: 'user', content: q, evidence_points: [], knowledge_citations: [], suggested_followups: [], model_meta: {}, created_at: now })
      const reply: CopilotChatResponse = {
        message_id: crypto.randomUUID(), elder_id: id, incident_id: incId,
        answer: `结合 ${person.display_name} 的档案（${person.health_profile?.chronic_conditions?.join('、') || '暂无慢病'}）与近期 10 Hz 遥测，建议优先电话核实意识状态，并重点排查${person.health_profile?.home_hazards?.join('、') || '地面防滑'}。`,
        evidence_points: [`居住方式：${person.living_mode}`, `慢病史：${person.health_profile?.chronic_conditions?.join('、') || '无'}`],
        knowledge_citations: [{ kb_id: 'kb_emg_01', title: mockKbCards.kb_emg_01.title, category: 'emergency_triage', source: mockKbCards.kb_emg_01.source }],
        suggested_followups: ['生成电话回访提纲', '近期夜间活动有变化吗？'],
        model_meta: { is_fallback: true, route_tier: 'fallback', rag_mode: 'local_bm25', latency_ms: 15 },
        created_at: now,
      }
      state.copilotHistories[key].push({ message_id: reply.message_id, role: 'assistant', content: reply.answer, evidence_points: reply.evidence_points, knowledge_citations: reply.knowledge_citations, suggested_followups: reply.suggested_followups, model_meta: reply.model_meta, created_at: now })
      save(state)
      return response(reply)
    }
    if (route === 'copilot/draft' && method === 'POST') {
      const draftType = String(body.draft_type ?? 'callback_script')
      if (user.role === 'family' && (draftType === 'care_note' || draftType === 'shift_handover')) {
        return error(403, '家属账号无权生成机构处置或交接班草稿')
      }
      const draftResp: CopilotDraftResponse = {
        draft_type: draftType,
        title: `${person.display_name} · ${draftType === 'care_note' ? '工单处置备注' : draftType === 'shift_handover' ? '交接班纪要' : draftType === 'family_checklist' ? '居家自查清单' : '电话回访提纲'}`,
        content: `已结合 ${person.display_name}（${person.health_profile?.chronic_conditions?.join('、') || '常规监护'}）生成草稿：请先核实老人意识与疼痛情况，避免对骨质疏松高危老人盲目搬动，并跟进夜间走廊照明排查。`,
        checklist: ['核实意识清晰度与疼痛部位', '确认紧急联系人响应', '排查地面防滑与夜间照明'],
        knowledge_citations: [{ kb_id: 'kb_emg_01', title: mockKbCards.kb_emg_01.title, category: 'emergency_triage', source: mockKbCards.kb_emg_01.source }],
        model_meta: { is_fallback: true, route_tier: 'fallback', latency_ms: 12 },
      }
      return response(draftResp)
    }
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
          precursor_findings: fallCount ? ['10 Hz 遥测发现夜间离床段数升高', '近 72 小时存在未确认险情冲击'] : ['本周 10 Hz 日常节律总体平稳'],
          knowledge_citations: [{ kb_id: 'kb_pre_01', title: mockKbCards.kb_pre_01.title, category: 'proactive_prevention', source: mockKbCards.kb_pre_01.source }],
          proactive_risk_score: fallCount ? 68 : 10,
          model_meta: { provider: 'rule_based_fallback', is_fallback: true, rag_mode: 'local_bm25' },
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
  if (first === 'demo' && id === 'precursor-seed' && method === 'POST') {
    const targetElder = query.get('elder_id') || DEMO_ELDER
    const alert = (state.riskAlerts ?? []).find(a => a.elder_id === targetElder) ?? state.riskAlerts[0]
    return response({ elder_id: targetElder, device_id: DEMO_DEVICE, telemetry_points_added: 120, near_miss_events_added: 2, alert })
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
