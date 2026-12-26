import { expect, test } from '@playwright/test'
import { dateTimeLocal, login, requireE2EEnv } from './helpers'

test.describe('dashboard', () => {
  test.beforeEach(async ({ page }) => {
    await login(page, requireE2EEnv())
  })

  test('shows trend filters and fetches each supported range', async ({ page }) => {
    await expect(page.getByText('请求量趋势')).toBeVisible()
    await expect(page.getByText('24小时成功率', { exact: true })).toBeVisible()
    await expect(page.getByText('Invalid Date')).toHaveCount(0)

    await Promise.all([
      page.waitForResponse((response) => response.url().includes('/admin/dashboard') && response.url().includes('range=3d') && response.ok()),
      page.getByRole('button', { name: '近3天' }).click(),
    ])
    await expect(page.getByText('Invalid Date')).toHaveCount(0)

    await Promise.all([
      page.waitForResponse((response) => response.url().includes('/admin/dashboard') && response.url().includes('range=7d') && response.ok()),
      page.getByRole('button', { name: '近7天' }).click(),
    ])
    await expect(page.getByText('Invalid Date')).toHaveCount(0)

    const now = Date.now()
    await Promise.all([
      page.waitForResponse((response) => response.url().includes('/admin/dashboard') && response.url().includes('range=custom') && response.ok()),
      page.getByRole('button', { name: '自定义' }).click(),
    ])
    await page.getByLabel('开始时间').fill(dateTimeLocal(now - 2 * 60 * 60 * 1000))
    await Promise.all([
      page.waitForResponse((response) => response.url().includes('/admin/dashboard') && response.url().includes('range=custom') && response.ok()),
      page.getByLabel('结束时间').fill(dateTimeLocal(now)),
    ])
    await expect(page.getByText('Invalid Date')).toHaveCount(0)
  })

  test('opens the selected provider’s business logs from UTC midnight', async ({ page }) => {
    const panel = page.getByRole('region', { name: '上游渠道状态' })
    const row = panel.getByRole('listitem').first()
    const id = await row.locator('span.font-mono').innerText()
    await panel.getByRole('searchbox').fill(id)
    await row.getByRole('link', { name: /今日业务日志/ }).click()
    await expect(page.getByRole('heading', { name: '请求日志' })).toBeVisible()
    const params = new URL(page.url()).searchParams
    expect(params.get('provider')).toBe(id)
    expect(params.get('trafficClass')).toBe('business')
    expect(params.has('dateFrom')).toBeTruthy()
    expect(Number(params.get('dateFrom')) % 86_400_000).toBe(0)
    await page.getByRole('button', { name: '移除业务流量' }).click()
    await expect(page).not.toHaveURL(/trafficClass=/)
    expect(new URL(page.url()).searchParams.get('provider')).toBe(id)
  })
})
