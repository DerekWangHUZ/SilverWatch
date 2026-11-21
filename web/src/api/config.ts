export const mockMode = (import.meta.env.VITE_DATA_MODE || import.meta.env.MODE) === 'mock'
export const apiBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/+$/, '')

export function socketUrl(ticket: string) {
  const url = new URL(apiBase + '/api/v1/ws', window.location.origin)
  url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:'
  url.searchParams.set('ticket', ticket)
  return url
}
