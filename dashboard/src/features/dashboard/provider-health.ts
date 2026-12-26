import type { DashboardStats } from '@/types'
import { logViewSearchParams, toLocalDateTimeInput } from '@/features/logs/log-view'
import { DAY_MS, statusText } from './dashboard-data'

type ProviderHealth = DashboardStats['providerHealth'][number]

function diagnosis(provider: ProviderHealth) {
  if (provider.accountIssue === 'auth') return { priority: 0, detail: '检查上游凭证与账号权限' }
  if (provider.rechargeRequired || provider.accountIssue === 'insufficient_balance') {
    return { priority: 0, detail: '检查上游账号余额与额度' }
  }
  if (provider.status === 'down') return { priority: 1, detail: '检查渠道是否启用及上游连接' }
  if (provider.status === 'cooldown') return { priority: 2, detail: '路由冷却中，等待自动恢复' }
  if (provider.status === 'degraded') return { priority: 3, detail: '核对失败、超时和取消的请求' }
  return { priority: 4, detail: provider.requestsTotal ? '运行正常' : '今日尚无业务请求' }
}

export function providerHealthRows(providers: ProviderHealth[]) {
  return providers.map((provider) => {
    const { priority, detail } = diagnosis(provider)
    const needsAttention = priority < 4
    const status = provider.status === 'healthy' && needsAttention ? '账号异常' : statusText(provider.status)
    return { provider, status, priority, detail, needsAttention }
  }).sort((a, b) => a.priority - b.priority || b.provider.requestsTotal - a.provider.requestsTotal)
}

// The ledger aggregates provider usage from UTC midnight, independently of the chart range.
export function providerLogPath(provider: string, updatedAt: number) {
  const params = logViewSearchParams({
    provider,
    trafficClass: 'business',
    dateFrom: toLocalDateTimeInput(Math.floor(updatedAt / DAY_MS) * DAY_MS),
  }, 1, 50)
  return `/logs?${params}`
}
