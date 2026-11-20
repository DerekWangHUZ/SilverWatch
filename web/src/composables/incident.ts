import { reactive } from 'vue'
import { api, ApiError } from '../api/client'
import { useQuery } from './query'

export function useIncident(id: () => string) {
  const incident = reactive(useQuery(signal => api.incident(id(), signal)))
  const timeline = reactive(useQuery(signal => api.timeline(id(), signal)))
  const interpretation = reactive(useQuery(async signal => {
    try { return await api.interpretation(id(), signal) }
    catch (error) {
      if (error instanceof ApiError && error.status === 404) return undefined
      throw error
    }
  }))
  async function refresh(signal?: AbortSignal, propagate = false) {
    // Supplemental resources may fail independently. The event stays usable.
    await Promise.all([incident.refresh(signal, propagate), timeline.refresh(signal), interpretation.refresh(signal)])
  }
  function clear() { incident.clear(); timeline.clear(); interpretation.clear() }
  return { incident, timeline, interpretation, refresh, clear }
}
