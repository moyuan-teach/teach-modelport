import { describe, expect, it } from 'vitest'
import { logViewStateFromSearchParams } from '@/features/logs/log-view'
import type { DashboardStats } from '@/types'
import { providerTokens } from './dashboard-data'
import { providerHealthRows, providerLogPath } from './provider-health'

type Provider = DashboardStats['providerHealth'][number]

function channel(id: string, patch: Partial<Provider> = {}): Provider {
  return {
    providerId: id, displayName: id, status: 'healthy',
    requestsTotal: 0, successRate: 0, avgLatencyMs: 0, ...patch,
  }
}

describe('dashboard provider diagnosis', () => {
  it('surfaces account faults even when runtime health is nominal and leaves cached input untouched', () => {
    const input = [
      channel('idle'), channel('degraded', { status: 'degraded' }),
      channel('unavailable', { status: 'down' }), channel('cooling', { status: 'cooldown' }),
      channel('auth', { accountIssue: 'auth' }), channel('balance', { rechargeRequired: true }),
      channel('legacy', { accountIssue: 'insufficient_balance' }),
    ]
    const rows = providerHealthRows(input)
    expect(rows.map(({ provider }) => provider.providerId)).toEqual([
      'auth', 'balance', 'legacy', 'unavailable', 'cooling', 'degraded', 'idle',
    ])
    expect(input[0].providerId).toBe('idle')
    expect(rows.filter((row) => row.needsAttention)).toHaveLength(6)
    expect(rows[0].detail).toContain('凭证')
    expect(rows[1].detail).toContain('余额')
    expect(rows[2].detail).toContain('余额')
    expect(rows.at(-1)?.detail).toContain('尚无业务请求')
    expect(providerTokens(input[0])).toBeNull()
    expect(providerTokens(channel('zero', { inputTokensTotal: 0 }))).toBe(0)
    expect(providerTokens(channel('cached', { inputTokensTotal: 7, cacheReadTokensTotal: 3 }))).toBe(10)
  })

  it('retains the entire provider list and sorts equal health by activity', () => {
    const rows = providerHealthRows(Array.from({ length: 30 }, (_, i) =>
      channel(String(i), { requestsTotal: i }),
    ))
    expect(rows).toHaveLength(30)
    expect(rows[0].provider.providerId).toBe('29')
    expect(rows.some((row) => row.needsAttention)).toBe(false)
  })

  it('opens that provider’s business traffic from UTC midnight, including special characters', () => {
    const now = Date.UTC(2026, 11, 26, 20, 30, 46)
    const provider = 'alias/A & B+中文'
    const url = new URL(providerLogPath(provider, now), 'https://dashboard.invalid')
    expect(url.pathname).toBe('/logs')
    expect(url.searchParams.get('dateFrom')).toBe(String(Date.UTC(2026, 11, 26)))
    const { filters, page } = logViewStateFromSearchParams(url.searchParams, now)
    expect(page).toBe(1)
    expect(filters.provider).toBe(provider)
    expect(filters.trafficClass).toBe('business')
    expect(filters.dateTo).toBeUndefined()
    expect(new Date(filters.dateFrom!).getTime()).toBe(Date.UTC(2026, 11, 26))
  })
})
