import { expect, type Page } from '@playwright/test'

export async function login(page: Page, username: string) {
  await page.goto('/login')
  await page.getByLabel('账号', { exact: true }).fill(username)
  await page.getByLabel('密码', { exact: true }).fill(process.env.SW_TEST_PASSWORD ?? 'demo1234')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page).not.toHaveURL(/\/login/)
}
export async function runScene(page: Page, scenario: string) {
  await page.getByRole('link', { name: '实时演示', exact: true }).click()
  await expect(page.getByRole('heading', { name: '实时监护演示' })).toBeVisible()
  await expect(page.getByText(/已连接/).filter({ hasText: /推送已连接|实时已连接/ })).toBeVisible()
  await page.getByLabel('选择演示场景').selectOption(scenario)
  await page.getByRole('button', { name: '启动演示' }).click()
  await expect(page.getByText('运行中', { exact: true })).toBeVisible()
  await expect(page.getByText('10 Hz 遥测')).toBeVisible()
  await expect(page.getByText(/采样于/)).toBeVisible()
}
export async function verifyReplay(page: Page) {
  await expect(page.getByRole('heading', { name: '3D 姿态回放', exact: true })).toBeVisible()
  await expect(page.locator('.stage canvas')).toBeVisible()
  await expect(page.getByText('IMU 设备姿态估计')).toBeVisible()
  await expect(page.getByText('人体动作示意')).toBeVisible()
  const time = page.getByTestId('replay-time')
  await page.getByRole('button', { name: /冲击帧/ }).click()
  await expect(time).toHaveText('0.00 s')
  await page.getByRole('button', { name: /确认帧/ }).click()
  await expect(time).not.toHaveText('0.00 s')
  await page.getByLabel('回放速度').selectOption('2')
  await page.getByRole('button', { name: '重播' }).click()
  const fps = page.getByText(/实测 \d+ FPS/)
  await expect(fps).toBeVisible({ timeout: 10000 })
  const measured = await fps.textContent()
  console.log('WebGL headless playback: ' + measured)
  expect(Number(measured?.match(/\d+/)?.[0])).toBeGreaterThan(0)
  await page.getByRole('button', { name: '暂停', exact: true }).click()
  const pauseTime = await time.textContent()
  const afterPause = await time.evaluate(async element => {
    await new Promise(resolve => setTimeout(resolve, 120))
    return element.textContent
  })
  expect(afterPause).toBe(pauseTime)
  await page.getByRole('button', { name: '播放', exact: true }).click()
  await expect(time).not.toHaveText(pauseTime ?? '')
  await page.getByRole('button', { name: '暂停', exact: true }).click()
  await page.getByRole('slider', { name: '回放进度' }).press('End')
  await expect(time).not.toHaveText(pauseTime ?? '')
  const endTime = await time.textContent()
  const chart = page.getByRole('img', { name: '历史运动波形，点击曲线区域跳转' })
  await chart.click({ position: { x: 125, y: 110 } })
  await expect(time).not.toHaveText(endTime ?? '')
}
