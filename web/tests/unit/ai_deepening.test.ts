// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import InterpretationCard from '../../src/components/InterpretationCard.vue'
import ProactiveRiskCard from '../../src/components/ProactiveRiskCard.vue'
import { mockAI } from '../../src/mocks/scenes'

describe('AI deepening components', () => {
  it('renders 50 Hz motion phases and emits seek anchor on click', async () => {
    const wrapper = mount(InterpretationCard, {
      props: { data: mockAI, seekable: true },
    })
    expect(wrapper.text()).toContain('50 Hz 运动阶段拆解')
    const chips = wrapper.findAll('.phase-chip')
    expect(chips.length).toBeGreaterThanOrEqual(3)
    await chips[1].trigger('click')
    const emitted = wrapper.emitted('seek')
    expect(emitted).toBeTruthy()
    expect(typeof emitted?.[0]?.[0]).toBe('number')

    const staticWrapper = mount(InterpretationCard, {
      props: { data: mockAI, seekable: false },
    })
    expect(staticWrapper.find('.phase-chip').element.tagName).toBe('DIV')
  })

  it('renders proactive risk signals and recommendations', () => {
    const wrapper = mount(ProactiveRiskCard, {
      props: {
        elderId: 'eld_demo_01',
        data: {
          alert_id: 'rsk_1',
          elder_id: 'eld_demo_01',
          risk_score: 72,
          risk_level: 'high',
          status: 'active',
          window_mode: 'rolling_7d',
          signals: [
            {
              code: 'nocturnal_activity_anomaly',
              label: '夜间离床/活动异常',
              severity: 'high',
              baseline_value: '4%',
              recent_value: '20%',
              delta_label: '+180%',
              detail: '夜间活动明显高于基线',
            },
          ],
          summary: '夜间活动异常抬升，建议尽快排查夜灯。',
          recommendations: ['加装走廊红外感应夜灯'],
          family_tip: '近期夜间起身增多，请留意夜间照明。',
          knowledge_citations: [],
          metrics: {},
          model_meta: { rag_mode: 'local_bm25', latency_ms: 12 },
          ack_by: '',
          ack_note: '',
          ack_at: null,
          created_at: '2026-12-13T10:00:00+08:00',
        },
      },
    })
    expect(wrapper.text()).toContain('72/100')
    expect(wrapper.text()).toContain('夜间离床/活动异常')
    expect(wrapper.text()).toContain('加装走廊红外感应夜灯')
  })
})
