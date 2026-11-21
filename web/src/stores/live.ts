import { defineStore } from 'pinia'
import { onScopeDispose, ref, shallowRef, watch } from 'vue'
import { api } from '../api/client'
import { mockMode, socketUrl } from '../api/config'
import { Realtime, type Connection, type Push, type Topic, type Wire } from '../api/realtime'
import type { Elder } from '../api/model'
import { useSession } from './session'

export const useLive = defineStore('live', () => {
  const session = useSession()
  const status = ref<Connection>('offline')
  const message = shallowRef<Push>()
  const elders = shallowRef<Elder[]>([])
  const listeners = new Map<string, { topics: Topic[]; snapshot?: (signal: AbortSignal) => Promise<void> }>()
  function topics() {
    const base: Topic[] = session.role === 'family' ? ['me:notifications'] : ['incidents', 'devices']
    const candidates = [...base, ...Array.from(listeners.values()).flatMap(item => item.topics)]
    return [...new Set(candidates.filter(topic => session.role !== 'family' ||
      topic === 'me:notifications' ||
      (topic.startsWith('elder:') && session.user?.bound_elder_ids.includes(topic.slice(6)))))]
  }
  const socket = new Realtime({
    open: async signal => {
      if (mockMode) return (await import('../mocks/server')).openMockWire(session.token)
      // A rejected upgrade may surface as code 1006. REST can reliably
      // distinguish an expired JWT from a temporary transport failure.
      await api.me(signal)
      signal.throwIfAborted()
      // 一次性短时票据换发：长期 JWT 不进 WS 握手 URL
      const { ticket } = await api.wsTicket(signal)
      signal.throwIfAborted()
      return new WebSocket(socketUrl(ticket)) as unknown as Wire
    },
    topics,
    snapshot: async signal => {
      const refresh = [api.elders(signal).then(result => { if (!signal.aborted) elders.value = result.items })]
      await Promise.all([...refresh, ...[...listeners.values()].map(item => item.snapshot?.(signal))])
    },
    receive: push => { message.value = push },
    state: value => { status.value = value },
    expired: () => session.logout('实时连接会话已过期，请重新登录'),
  })

  let queued = false
  let lastTopics = ''
  function resubscribe() {
    if (queued) return
    queued = true
    queueMicrotask(() => {
      queued = false
      if (!session.token || !session.user) return
      const signature = topics().sort().join('|')
      if (signature !== lastTopics) {
        lastTopics = signature
        socket.start()
      }
    })
  }

  watch(() => [session.token, session.user?.user_id], ([token]) => {
    lastTopics = ''
    socket.stop()
    message.value = undefined
    elders.value = []
    if (token) resubscribe()
  }, { immediate: true })

  function listen(key: string, topics: Topic[], snapshot?: (signal: AbortSignal) => Promise<void>) {
    listeners.set(key, { topics, snapshot })
    resubscribe()
    return () => { listeners.delete(key); resubscribe() }
  }
  onScopeDispose(() => socket.stop())
  return { status, message, elders, listen }
})
