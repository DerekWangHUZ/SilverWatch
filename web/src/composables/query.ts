import { onScopeDispose, shallowRef } from 'vue'
import { ApiError, errorText } from '../api/client'

export function useQuery<T>(fetcher: (signal: AbortSignal) => Promise<T>) {
  const data = shallowRef<T>()
  const error = shallowRef('')
  const loading = shallowRef(false)
  let request: AbortController | undefined

  async function refresh(external?: AbortSignal, propagate = false) {
    request?.abort()
    const mine = request = new AbortController()
    const signal = external ? AbortSignal.any([external, mine.signal]) : mine.signal
    loading.value = true
    error.value = ''
    try {
      const next = await fetcher(signal)
      if (!signal.aborted) data.value = next
    } catch (cause) {
      if (!signal.aborted) {
        error.value = errorText(cause)
        if (propagate && !(cause instanceof ApiError && cause.status >= 400 && cause.status < 500)) throw cause
      }
    } finally {
      if (mine === request) loading.value = false
    }
  }
  function clear() {
    request?.abort()
    data.value = undefined
    error.value = ''
  }
  onScopeDispose(() => request?.abort())
  return { data, error, loading, refresh, clear }
}
