import { expect, test } from '@playwright/test'
import { login, runScene, verifyReplay } from './flows'

test('FastAPI REST 与 WebSocket 完成合成跌倒、规则模板、工单、通知与 3D', async ({ page, context }) => {
  const errors: string[] = []
  const types = new Set<string>()
  page.on('pageerror', error => errors.push(error.message))
  page.on('websocket', ws => {
    if (new URL(ws.url()).pathname !== '/api/v1/ws') return
    ws.on('framereceived', event => {
      if (typeof event.payload === 'string') {
        const msg: unknown = JSON.parse(event.payload)
        if (msg && typeof msg === 'object' && 'type' in msg && typeof msg.type === 'string') types.add(msg.type)
      }
    })
  })
  await login(page, 'caregiver_demo')
  await expect(page.getByRole('heading', { name: '监护总览' })).toBeVisible()
  await expect(page.getByText('API · 实时服务')).toBeVisible()
  await page.getByRole('link', { name: '老人档案', exact: true }).click()
  await expect(page.getByRole('heading', { name: /张奶奶/ })).toBeVisible()
  const family = await context.newPage()
  const familyTopics = new Set<string>()
  let familyNotification = false
  let familyConnections = 0
  family.on('websocket', ws => {
    if (new URL(ws.url()).pathname !== '/api/v1/ws') return
    familyConnections++
    ws.on('close', () => { familyConnections-- })
    ws.on('framesent', event => {
      if (typeof event.payload !== 'string') return
      const message = JSON.parse(event.payload) as { op?: string; topics?: string[] }
      if (message.op === 'subscribe') message.topics?.forEach(topic => familyTopics.add(topic))
    })
    ws.on('framereceived', event => {
      if (typeof event.payload !== 'string') return
      const message = JSON.parse(event.payload) as { type?: string }
      if (message.type === 'notification.created') familyNotification = true
    })
  })
  await login(family, 'family_demo')
  await expect(family.getByRole('heading', { name: /张奶奶/ })).toBeVisible()
  await expect(family.getByRole('heading', { name: /李爷爷/ })).toHaveCount(0)
  await expect(family.getByText('实时已连接', { exact: true })).toBeVisible()
  await expect.poll(() => [...familyTopics].sort()).toEqual(['elder:eld_demo_01', 'me:notifications'])

  await page.bringToFront()
  await runScene(page, 'fall_getup')
  await expect(page.getByText('疑似跌倒 · 确认中')).toBeVisible({ timeout: 14000 })
  await expect(page.getByRole('link', { name: '查看工单' })).toBeVisible({ timeout: 15000 })
  await expect(page.getByText('规则模板 · 降级')).toBeVisible({ timeout: 12000 })
  await expect(page.getByText('起身后解除', { exact: true })).toBeVisible({ timeout: 12000 })
  await expect(page.getByText('待确认处置', { exact: true })).toBeVisible()
  for (const type of ['ws.subscribed', 'telemetry.batch', 'incident.suspected', 'incident.created', 'incident.updated', 'incident.ai_ready']) {
    expect(types.has(type), type).toBe(true)
  }
  await page.getByRole('link', { name: '查看工单' }).click()
  await expect(page).toHaveURL(/\/incidents\/[^/]+$/)
  const incidentUrl = page.url()
  await page.getByLabel('处置备注').fill('前端联调记录')
  await page.getByRole('button', { name: '接警确认' }).click()
  await expect(page.getByText('已接警', { exact: true })).toBeVisible()
  const clipResponse = page.waitForResponse(response =>
    new URL(response.url()).pathname.endsWith('/clip') && response.request().method() === 'GET' && response.ok())
  await page.getByRole('link', { name: '3D 姿态回放', exact: true }).click()
  const clip = await (await clipResponse).json()
  expect(clip).toMatchObject({ incident_id: incidentUrl.split('/').at(-1), rate_hz: 50 })
  expect(clip.t_rel_ms[clip.impact_index]).toBe(0)
  expect(clip.t_rel_ms).toHaveLength(clip.sample_count)
  await verifyReplay(page)

  await family.bringToFront()
  await expect.poll(() => familyNotification).toBe(true)
  await family.locator('.notice-list button').first().click()
  await expect(family.getByRole('heading', { name: '通知详情' })).toBeVisible()
  await family.getByRole('link', { name: '查看事件与照护进度' }).click()
  await expect(family).toHaveURL(incidentUrl)
  await expect(family.getByText('已接警', { exact: true })).toBeVisible()
  await family.getByRole('button', { name: '退出登录' }).click()
  await expect(family).toHaveURL(/\/login/)
  await expect.poll(() => familyConnections).toBe(0)
  await login(family, 'family_demo2')
  await family.goto(incidentUrl)
  await expect(family.getByRole('alert')).toBeVisible()
  expect(errors).toEqual([])
})
