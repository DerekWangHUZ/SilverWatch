// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import WeeklyReportCard from '../../src/components/WeeklyReportCard.vue'
import type { WeeklyReport } from '../../src/api/model'

const base: WeeklyReport = {
  report_id: 'rpt_test',
  elder_id: 'eld_test',
  period_key: '2026-12-01_2026-12-07',
  period_start: '2026-12-01',
  period_end: '2026-12-07',
  status: 'ready',
  created_at: '2026-12-08T08:00:00+08:00',
  content: {
    summary: '近 7 天确认跌倒 1 次，记录未确认冲击 2 次，活动趋势总体平稳。',
    risk_level: 'high',
    fall_count: 1,
    near_miss_count: 2,
    activity_trend: 'stable',
    recommendations: ['回访跌倒工单', '检查夜间照明'],
    family_summary: '本周记录到一次跌倒，照护人员会尽快回访确认。',
    precursor_findings: [],
    knowledge_citations: [],
    model_meta: { is_fallback: false },
  },
}

it('renders a model-generated report', () => {
  const wrapper = mount(WeeklyReportCard, { props: { data: base } })
  expect(wrapper.text()).toContain('大模型生成')
  expect(wrapper.text()).toContain('确认跌倒')
  expect(wrapper.text()).toContain('1 次')
  expect(wrapper.text()).toContain('回访跌倒工单')
  wrapper.unmount()
})

it('labels a rule-template fallback report', async () => {
  const wrapper = mount(WeeklyReportCard, { props: { data: base } })
  await wrapper.setProps({
    data: { ...base, status: 'fallback', content: { ...base.content, model_meta: { is_fallback: true } } },
  })
  expect(wrapper.text()).toContain('规则模板')
  expect(wrapper.text()).not.toContain('大模型生成')
  wrapper.unmount()
})

it('shows the empty state when no report exists', () => {
  const wrapper = mount(WeeklyReportCard)
  expect(wrapper.text()).toContain('周报尚未生成')
  wrapper.unmount()
})
