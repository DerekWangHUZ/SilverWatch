import { onScopeDispose, watch } from 'vue'
import type { Push, Topic } from '../api/realtime'
import { useLive } from '../stores/live'

export function monitor(
  key: string, topics: Topic[], refresh: (signal?: AbortSignal, propagate?: boolean) => Promise<void>,
  relevant: (push: Push) => boolean, interval = 0,
) {
  const live = useLive()
  const unsubscribe = live.listen(key, topics, signal => refresh(signal, true))
  let scheduled: ReturnType<typeof setTimeout> | undefined
  watch(() => live.message, message => {
    if (!message || !relevant(message)) return
    clearTimeout(scheduled)
    scheduled = setTimeout(() => { void refresh() }, 180)
  }, { flush: 'sync' })
  void refresh()
  const timer = interval ? setInterval(() => { if (!document.hidden) void refresh() }, interval) : undefined
  onScopeDispose(() => { unsubscribe(); clearTimeout(scheduled); clearInterval(timer) })
}
export const isIncidentPush = (push: Push) => push.type.startsWith('incident.') && push.type !== 'incident.suspected'
