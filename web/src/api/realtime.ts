import wsSchema from '../../../docs/contracts/ws-messages.schema.json'
import { isNumber, isPoint, isRecord } from './model'

export type Topic = 'incidents' | 'devices' | 'me:notifications' | `elder:${string}`
export type Connection = 'offline' | 'connecting' | 'syncing' | 'online' | 'retrying'
type PushType = 'telemetry.batch' | 'device.status.changed' | 'incident.suspected' |
  'incident.created' | 'incident.updated' | 'incident.ai_ready' | 'notification.created' | 'risk.alert.created'
type MessageType = PushType | 'ws.subscribed' | 'ws.pong'
export interface Push {
  type: MessageType
  topic: string
  ts: string
  data: Record<string, unknown>
}
export interface Wire {
  onopen: (() => void) | null
  onmessage: ((event: { data: unknown }) => void) | null
  onclose: ((event: { code: number }) => void) | null
  onerror: (() => void) | null
  send(text: string): void
  close(): void
}

const allowed = new Set<string>(wsSchema.definitions.serverMessage.properties.type.enum)

export function parsePush(raw: unknown): Push | undefined {
  if (typeof raw !== 'string') return
  try {
    const msg: unknown = JSON.parse(raw)
    if (!isRecord(msg) || typeof msg.type !== 'string' || !allowed.has(msg.type) ||
        typeof msg.topic !== 'string' || typeof msg.ts !== 'string' ||
        !Number.isFinite(Date.parse(msg.ts)) || !isRecord(msg.data)) return
    const d = msg.data
    switch (msg.type) {
      case 'ws.subscribed':
        if (!Array.isArray(d.topics) || !d.topics.every(t => typeof t === 'string')) return
        break
      case 'telemetry.batch':
        if (typeof d.device_id !== 'string' || !Array.isArray(d.points) || !d.points.every(isPoint)) return
        break
      case 'incident.suspected':
        if (typeof d.event_id !== 'string' || typeof d.device_id !== 'string' ||
            typeof d.occurred_at !== 'string' || !Number.isFinite(Date.parse(d.occurred_at)) ||
            (d.status !== 'pending' && d.status !== 'cancelled') ||
            (d.status === 'pending' && !isNumber(d.impact_acc_g))) return
        break
      case 'device.status.changed':
        if (typeof d.device_id !== 'string') return
        break
      case 'notification.created':
        if (typeof d.notification_id !== 'string') return
        break
      case 'incident.created':
      case 'incident.updated':
      case 'incident.ai_ready':
        if (typeof d.incident_id !== 'string') return
        break
      case 'risk.alert.created':
        if (typeof d.alert_id !== 'string' || typeof d.elder_id !== 'string') return
        break
    }
    return msg as unknown as Push
  } catch {
    return
  }
}

export interface RealtimeOptions {
  open: (signal: AbortSignal) => Promise<Wire>
  topics: () => Topic[]
  snapshot: (signal: AbortSignal) => Promise<void>
  receive: (message: Push) => void
  state: (state: Connection) => void
  expired: () => void
}

export class Realtime {
  private socket?: Wire
  private abort?: AbortController
  private retry?: ReturnType<typeof setTimeout>
  private heartbeat?: ReturnType<typeof setInterval>
  private deadline?: ReturnType<typeof setTimeout>
  private generation = 0
  private attempts = 0
  private seen = new Map<string, number>()

  constructor(private readonly options: RealtimeOptions) {}

  start() {
    this.stop()
    this.open()
  }

  stop() {
    this.release()
    this.attempts = 0
    this.seen.clear()
    this.options.state('offline')
  }

  private release() {
    this.generation++
    this.abort?.abort()
    clearTimeout(this.retry)
    clearTimeout(this.deadline)
    clearInterval(this.heartbeat)
    if (this.socket) {
      this.socket.onopen = this.socket.onmessage = this.socket.onclose = this.socket.onerror = null
      this.socket.close()
      this.socket = undefined
    }
  }

  private open() {
    const generation = ++this.generation
    const active = () => generation === this.generation
    const abort = this.abort = new AbortController()
    this.options.state('connecting')
    const reconnect = () => {
      if (!active()) return
      this.release()
      this.options.state('retrying')
      const delay = Math.min(30000, 700 * 2 ** Math.min(this.attempts++, 6))
      this.retry = setTimeout(() => this.open(), delay + Math.random() * 400)
    }
    this.deadline = setTimeout(reconnect, 20000)
    void this.options.open(abort.signal).then(socket => {
      if (!active()) { socket.close(); return }
      this.socket = socket
      let phase: 'opening' | 'first' | 'ack' | 'snapshot' | 'online' = 'opening'
      const buffer: Push[] = []
      let pongAt = Date.now()
      socket.onopen = async () => {
        phase = 'first'
        this.options.state('syncing')
        try {
          await this.options.snapshot(abort.signal)
          if (!active()) return
          phase = 'ack'
          socket.send(JSON.stringify({ op: 'subscribe', topics: [...new Set(this.options.topics())].slice(0, 32) }))
        } catch {
          reconnect()
        }
        if (active()) {
          pongAt = Date.now()
          this.heartbeat = setInterval(() => {
            if (Date.now() - pongAt > 35000) { reconnect(); return }
            try { socket.send(JSON.stringify({ op: 'ping' })) } catch { reconnect() }
          }, 15000)
        }
      }
      socket.onmessage = async event => {
        const message = parsePush(event.data)
        if (!message || !active()) return
        if (message.type === 'ws.pong') { pongAt = Date.now(); return }
        if (message.type === 'ws.subscribed') {
          if (phase !== 'ack') return
          phase = 'snapshot'
          try {
            // REST before subscription, then reconcile once subscribed. Hold pushes
            // until the second snapshot commits, including pushes that beat the ACK.
            await this.options.snapshot(abort.signal)
            if (!active()) return
            for (const push of buffer) this.deliver(push)
            buffer.length = 0
            phase = 'online'
            clearTimeout(this.deadline)
            this.attempts = 0
            this.options.state('online')
          } catch {
            reconnect()
          }
          return
        }
        if (phase === 'online') this.deliver(message)
        else if (phase === 'ack' || phase === 'snapshot') {
          if (buffer.length >= 1024) reconnect()
          else buffer.push(message)
        }
      }
      socket.onerror = reconnect
      socket.onclose = event => {
        if (event.code === 4401 && active()) {
          this.stop()
          this.options.expired()
        } else reconnect()
      }
    }).catch(reconnect)
  }

  private deliver(message: Push) {
    const now = Date.now()
    const key = message.type + ':' + JSON.stringify(message.data)
    if ((this.seen.get(key) ?? 0) + 1500 > now) return
    this.seen.set(key, now)
    if (this.seen.size > 512) {
      const oldest = this.seen.keys().next().value
      if (oldest !== undefined) this.seen.delete(oldest)
    }
    this.options.receive(message)
  }
}
