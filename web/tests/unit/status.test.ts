// @vitest-environment jsdom
import { mount } from '@vue/test-utils'
import { expect, it } from 'vitest'
import InterpretationCard from '../../src/components/InterpretationCard.vue'
import { edgeState } from '../../src/labels'
import { mockAI } from '../../src/mocks/scenes'

it('labels fallback even if summary status is ready', () => {
  const wrapper = mount(InterpretationCard, {
    props: { data: { ...mockAI, status: 'ready' } },
  })
  expect(wrapper.text()).toContain('规则模板 · 降级')
  expect(wrapper.text()).not.toContain('大模型解读')
  wrapper.unmount()
})
it('shows pending and failed interpretations without replacing the event shell', async () => {
  const wrapper = mount(InterpretationCard, { props: { loading: true } })
  expect(wrapper.text()).toContain('正在生成')
  await wrapper.setProps({ loading: false, data: { ...mockAI, status: 'failed', model_meta: {} } })
  expect(wrapper.text()).toContain('本次解读生成失败')
  wrapper.unmount()
})
it('distinguishes suspected impact from a confirmed fall', () => {
  expect(edgeState('FALL_PENDING')).toBe('冲击 · 待确认')
  expect(edgeState(3)).toBe('跌倒已确认')
})
