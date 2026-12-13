import type { components, paths } from './schema'

type S = components['schemas']
export type User = S['UserOut']
export type Credentials = S['LoginRequest']
export type Role = 'caregiver' | 'family' | 'demo'
export type Elder = S['ElderCard']
export type ElderHealthProfile = S['ElderHealthProfile']
export type Device = S['DeviceOut']
export type Incident = S['IncidentOut']
export type Action = S['ActionRequest']['action']
export type Interpretation = S['InterpretationOut']
export type MotionPhase = S['MotionPhase']
export type MotionSemantics = S['MotionSemanticsOut']
export type KnowledgeCitation = S['KnowledgeCitation']
export type KnowledgeCard = S['KnowledgeCardOut']
export type ProactiveAlert = S['ProactiveAlertOut']
export type ProactiveSignal = S['ProactiveSignal']
export type CopilotChatResponse = S['CopilotChatResponse']
export type CopilotHistoryItem = S['CopilotHistoryItem']
export type CopilotDraftType = S['CopilotDraftRequest']['draft_type']
export type CopilotDraftResponse = S['CopilotDraftResponse']
export type Timeline = S['TimelineResponse']
export type Notification = S['NotificationOut']
export type Point = S['TelemetryPointOut']
export type Scenario = S['DemoScenarioOut']
export type Run = S['DemoRunOut']
export type WeeklyReport = S['WeeklyReportOut']
export type WeeklyReportContent = S['WeeklyReportContent']
export type IncidentFilters = paths['/api/v1/incidents']['get']['parameters']['query']

// FastAPI returns a raw JSON response for the dual CSV/JSON endpoint, so its
// OpenAPI schema is empty. This guard mirrors app/schemas/api.py::ClipResponse.
export const clipColumns = [
  't_rel_ms', 'acc_x_g', 'acc_y_g', 'acc_z_g', 'acc_mag_g',
  'gyro_x_dps', 'gyro_y_dps', 'gyro_z_dps', 'state',
] as const
export type Clip = Record<(typeof clipColumns)[number], number[]> & {
  incident_id: string
  event_id: string
  rate_hz: number
  sample_count: number
  impact_index: number
  confirm_index: number
}

export function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value)
}

export function isNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

export function isPoint(value: unknown): value is Point {
  if (!isRecord(value)) return false
  return typeof value.ts === 'string' && Number.isFinite(Date.parse(value.ts)) &&
    Array.isArray(value.acc_g) && value.acc_g.length === 3 && value.acc_g.every(isNumber) &&
    isNumber(value.acc_peak_g) && isNumber(value.gyro_peak_dps) && isNumber(value.csi_var) &&
    isNumber(value.state) && Number.isInteger(value.state) && value.state >= 0 && value.state <= 3
}

export function parseClip(value: unknown): Clip {
  if (isRecord(value) && typeof value.incident_id === 'string' && typeof value.event_id === 'string' &&
      isNumber(value.rate_hz) && value.rate_hz > 0 &&
      ['sample_count', 'impact_index', 'confirm_index'].every(key => Number.isInteger(value[key])) &&
      clipColumns.every(key => Array.isArray(value[key]) && value[key].every(isNumber))) {
    return value as Clip
  }
  throw new Error('回放片段的字段或格式无效')
}
