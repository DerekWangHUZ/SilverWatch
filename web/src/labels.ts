export const edgeStates = ['静止', '走动', '冲击 · 待确认', '跌倒已确认']
export const edgeCodes = ['IDLE', 'WALK', 'FALL_PENDING', 'FALL_CONFIRMED']
export const edgeState = (value?: string | number) => {
  const index = typeof value === 'number' ? value : edgeCodes.indexOf((value ?? '').toUpperCase())
  return edgeStates[index] ?? '暂无状态'
}
export const roleNames = { caregiver: '照护工作台', family: '家属关怀', demo: '实时演示' }
export const careLabels: Record<string, string> = {
  open: '待确认处置', acknowledged: '已接警', dispatched: '已派单', resolved: '已完成', false_alarm: '已标记误报',
}
export const alarmLabels: Record<string, string> = {
  alarming: '现场告警中', cleared_auto_getup: '起身后解除',
}
export const severityLabels: Record<string, string> = { low: '低风险', medium: '中风险', high: '高风险', critical: '紧急' }
export const aiLabels: Record<string, string> = {
  pending: '正在生成', ready: '大模型解读', fallback: '规则模板 · 降级', failed: '生成失败',
}
export const actionLabels = { ack: '接警确认', dispatch: '安排处置', resolve: '确认完成', mark_false_alarm: '标记误报' }
export const availableActions = {
  open: ['ack', 'mark_false_alarm'],
  acknowledged: ['dispatch', 'resolve', 'mark_false_alarm'],
  dispatched: ['resolve'],
} as const
export const sourceName = (source: string) => ({
  live: '真机设备', replay: '重放 · 以场景来源为准', synthetic: '合成模拟',
}[source] ?? source)
export const dateTime = (value?: string | null) => value ? new Date(value).toLocaleString('zh-CN', {
  month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false,
}) : '暂无'
export const clockTime = (value: string | number) => new Date(value).toLocaleTimeString('zh-CN', { hour12: false })
export const proactiveRiskLabels: Record<string, string> = {
  low: '基线平稳', elevated: '前兆抬升', high: '高前兆风险',
}
export const ragModeLabels: Record<string, string> = {
  hybrid_embedding: 'MaaS 向量 + BM25 混合检索', local_bm25: '本地循证知识库检索',
}
export const routeTierLabels: Record<string, string> = {
  fast: 'MaaS 应急低延迟模型', reasoning: 'MaaS 深度推理模型', fallback: '规则模板兜底',
}
export const kbCategoryLabels: Record<string, string> = {
  emergency_triage: '应急处置', chronic_care: '慢病关联', home_safety: '适老改造', proactive_prevention: '前兆预防',
}
