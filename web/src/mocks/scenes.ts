import confirmed from '../../../docs/contracts/fixtures/event_fall_confirmed.json'
import aiSample from '../../../docs/contracts/fixtures/interpretation_ready.json'
import telemetrySample from '../../../docs/contracts/fixtures/telemetry_batch_10hz.json'
import type { Clip, Interpretation, Point, Scenario } from '../api/model'

export const peak = confirmed.body.payload.peak_acc_g
export const delay = confirmed.body.payload.confirm_latency_ms
export const mockAI: Interpretation = {
  ...aiSample,
  status: 'fallback',
  headline: '检测到冲击并确认跌倒',
  narrative: '片段中检测到明显冲击，随后进入静止确认窗口。请结合实际情况核实老人状态。',
  caregiver_brief: '请尽快联系老人，核实状态并记录处置进展。',
  family_notice: '设备检测到跌倒，照护人员已收到通知。您可以联系老人或照护人员了解情况。',
  model_meta: { is_fallback: true, provider: 'mock_rule_template', route_tier: 'fallback', rag_mode: 'local_bm25', latency_ms: 12 },
  motion_semantics: {
    available: true,
    rate_hz: 50,
    sample_count: 751,
    pre_activity: 'walking',
    pre_walk_ratio: 0.72,
    pre_avg_gyro_dps: 48.0,
    primary_peak_g: peak,
    peak_gyro_dps: 202.0,
    impulse_duration_ms: 140,
    secondary_impact_detected: true,
    secondary_impact_g: 2.15,
    secondary_impact_ms: 240,
    posture_change_deg: 82.4,
    posture_shift_label: 'lying_transition',
    confirm_twitch_count: 1,
    struggle_attempt_count: 0,
    post_confirm_recovery: false,
    final_posture_delta_deg: 81.0,
    phases: [
      { phase_id: 'pre_impact', label: '冲击前状态', start_ms: -4000, end_ms: 0, anchor_ms: -500, summary: '走动状态（均角速度 48°/s）' },
      { phase_id: 'impact', label: '主冲击瞬间', start_ms: 0, end_ms: 300, anchor_ms: 0, summary: `峰值 ${peak.toFixed(2)}g，+240ms 二次回弹` },
      { phase_id: 'confirm_window', label: '静止确认窗', start_ms: 0, end_ms: delay, anchor_ms: delay, summary: '姿态角变化 82.4°（由立转卧）' },
      { phase_id: 'post_confirm', label: '确认后演化', start_ms: delay, end_ms: 11000, anchor_ms: 9000, summary: '持续卧地静止，未见起身' },
    ],
  },
  knowledge_citations: [
    { kb_id: 'kb_emg_01', title: '骨质疏松或高龄疑似髋部骨折禁止盲目搬动', category: 'emergency_triage', source: '《中国老年人跌倒干预技术指南》' },
    { kb_id: 'kb_emg_02', title: '二次撞击或头部回弹需重点排查延迟性颅内出血', category: 'emergency_triage', source: '中华护理学会共识' },
  ],
  reasoning_steps: [
    '50 Hz 波形显示冲击前处于走动状态，主冲击后 +240ms 伴随二次磕碰',
    '确认窗姿态倾角变化 82.4° 提示由立转卧，且结合骨质疏松画像禁止盲目搬动',
  ],
}
export const scenarios: Scenario[] = [
  { scenario_id: 'fall_lying', title: '跌倒后持续躺卧', duration_s: 15, description: '冲击后进入静止确认，告警持续，生成待处理工单。' },
  { scenario_id: 'fall_getup', title: '跌倒后自行起身', duration_s: 15, description: '起身后解除现场告警，照护流程独立推进。' },
  { scenario_id: 'quick_sitdown', title: '快速坐下', duration_s: 12, description: '冲击触发待确认，运动恢复后取消疑似告警。' },
  { scenario_id: 'outage_replay', title: '断网补传模拟', duration_s: 15, description: '模拟边云断流及延迟抵达的事件。' },
]
export const impactAt = 4000
export const confirmationAt = impactAt + delay
export const getupAt = 10000

export function motion(t: number, scenario: string) {
  const sitting = scenario === 'quick_sitdown'
  const rising = scenario === 'fall_getup'
  const near = t - impactAt
  const start = Math.max(0, Math.min(1, near / 440))
  const riseTime = t - getupAt + 480
  const end = rising ? Math.max(0, Math.min(1, riseTime / 480)) : 0
  const tilt = (sitting ? 0.42 : Math.PI / 2) * start * (1 - end)
  const moving = start < 1 || (rising && end > 0)
  const wobble = moving ? 0.07 * Math.sin(t / 130) : 0
  const shake = near >= 0 && near < 100 ? peak - 1 : 0
  const ax = Math.sin(tilt) + wobble
  const ay = wobble
  const az = Math.cos(tilt) + shake
  const gyro = near >= 0 && start < 1 ? (sitting ? -55 : -202) : end > 0 && end < 1 ? 187.5 : 0
  const state = near < 0 ? 1 : sitting ? near < 830 ? 2 : 1
    : t < confirmationAt ? 2 : rising && t >= getupAt ? 1 : 3
  return { ax, ay, az, gyro, state }
}

export function point(t: number, start: number, scenario: string): Point {
  const m = motion(t, scenario)
  const seed = telemetrySample.body.points[0]
  return {
    ts: new Date(start + t).toISOString(), acc_g: [m.ax, m.ay, m.az],
    acc_peak_g: Math.hypot(m.ax, m.ay, m.az), gyro_peak_dps: Math.abs(m.gyro),
    csi_var: seed.csi_var, state: m.state,
  }
}

export function sceneClip(incidentId: string, eventId: string, scenario: string): Clip {
  const sample_count = 751
  const rows = Array.from({ length: sample_count }, (_, index) => motion(index * 20, scenario))
  return {
    incident_id: incidentId, event_id: eventId, rate_hz: 50, sample_count,
    impact_index: impactAt / 20, confirm_index: Math.ceil(confirmationAt / 20),
    t_rel_ms: rows.map((_, i) => i * 20 - impactAt),
    acc_x_g: rows.map(r => r.ax), acc_y_g: rows.map(r => r.ay), acc_z_g: rows.map(r => r.az),
    acc_mag_g: rows.map(r => Math.hypot(r.ax, r.ay, r.az)),
    gyro_x_dps: rows.map(() => 0), gyro_y_dps: rows.map(r => r.gyro), gyro_z_dps: rows.map(() => 0),
    state: rows.map(r => r.state),
  }
}
