import { describe, expect, it } from 'vitest'

import type { RequestLog } from '@/types'
import { logViewSearchParams, logViewStateFromSearchParams, reversedLogRange, timeRangeToDates } from '@/features/logs/log-view'
import {
  clampLogPage,
  costFormula,
  displayedLogCost,
  mergeProviderOptions,
  toolOutcomeLabel,
} from './log-utils'

describe('log page helpers', () => {
  it('merges the provider catalog with legacy log values and the active selection', () => {
    const logs = [
      { provider: 'legacy-provider' },
      { provider: 'DEEPSEEK' },
    ] as RequestLog[]

    expect(mergeProviderOptions(
      ['deepseek', 'openai'],
      logs,
      'removed-provider',
    )).toEqual([
      'deepseek',
      'legacy-provider',
      'openai',
      'removed-provider',
    ])
  })

  it('clamps a stale page to the current valid range', () => {
    expect(clampLogPage(8, 3)).toBe(3)
    expect(clampLogPage(0, 3)).toBe(1)
    expect(clampLogPage(2, 0)).toBe(1)
  })

  it('creates datetime-local ranges without applying the timezone offset twice', () => {
    const now = Date.UTC(2026, 6, 11, 12, 30)
    const range = timeRangeToDates('1h', now)

    expect(new Date(range.dateTo).getTime()).toBe(now)
    expect(new Date(range.dateFrom).getTime()).toBe(now - 60 * 60 * 1_000)
  })

  it('defaults an unfiltered log view to the most recent 24 hours', () => {
    const now = Date.UTC(2026, 6, 19, 1, 30)
    const state = logViewStateFromSearchParams(new URLSearchParams(), now)

    expect(new Date(state.filters.dateTo!).getTime()).toBe(now)
    expect(new Date(state.filters.dateFrom!).getTime()).toBe(now - 24 * 60 * 60 * 1_000)
  })

  it('round-trips shareable filters using timezone-stable epoch values', () => {
    const dateFrom = '2026-07-11T08:30'
    const dateTo = '2026-07-11T09:45'
    const params = logViewSearchParams({
      search: 'request-123',
      provider: 'deepseek',
      status: 'error',
      stream: 'stream',
      toolUse: 'requested',
      trafficClass: 'business',
      dateFrom,
      dateTo,
    }, 3, 100)

    expect(params.get('dateFrom')).toBe(String(new Date(dateFrom).getTime()))
    expect(params.get('dateTo')).toBe(String(new Date(dateTo).getTime()))

    const state = logViewStateFromSearchParams(params)
    expect(state).toMatchObject({
      page: 3,
      pageSize: 100,
      filters: {
        search: 'request-123',
        provider: 'deepseek',
        status: 'error',
        stream: 'stream',
        toolUse: 'requested',
        trafficClass: 'business',
      },
    })
    expect(new Date(state.filters.dateFrom!).getTime()).toBe(new Date(dateFrom).getTime())
    expect(new Date(state.filters.dateTo!).getTime()).toBe(new Date(dateTo).getTime())
  })

  it('ignores invalid status, paging, and date URL values', () => {
    const state = logViewStateFromSearchParams(new URLSearchParams({
      status: 'maybe',
      stream: 'sometimes',
      toolUse: 'sometimes',
      trafficClass: 'other',
      page: '-2',
      pageSize: '999',
      dateFrom: 'not-a-date',
      dateTo: '99999999999999999999',
    }))

    expect(state).toEqual({ filters: {}, page: 1, pageSize: 50 })
  })

  it('rejects inverted ranges while allowing an inclusive minute and open bounds', () => {
    const from = '2026-07-11T08:30'
    expect(reversedLogRange({ dateFrom: from, dateTo: '2026-07-11T08:29' })).toBe(true)
    expect(reversedLogRange({ dateFrom: from, dateTo: from })).toBe(false)
    expect(reversedLogRange({ dateFrom: from })).toBe(false)
    expect(reversedLogRange({ dateTo: from })).toBe(false)
  })

  it('uses the same billable amount on all layouts, preserving an explicit zero and missing evidence', () => {
    expect(displayedLogCost({ billableCost: 0, costEstimate: 2 })).toBe('$0.000000')
    expect(displayedLogCost({ billableCost: 0.00123, costEstimate: 2 })).toBe('$0.001230')
    expect(displayedLogCost({ billableCost: null, costEstimate: 2 })).toBe('$2.000000')
    expect(displayedLogCost({})).toBe('—')
  })

  it('formats costFormula without a trailing plus before equals', () => {
    const formula = costFormula({
      inputTokens: 3687,
      cacheWriteTokens: 0,
      cacheReadTokens: 2380,
      outputTokens: 7190,
      costEstimate: 0.058831,
      modelPricing: {
        inputPerMillion: 1.25,
        cacheWritePerMillion: 1.25,
        cacheReadPerMillion: 0.125,
        outputPerMillion: 7.5,
      },
    } as RequestLog)

    expect(formula).toBe(
      '3,687 × $1.25/1M + 0 × $1.25/1M + 2,380 × $0.125/1M + 7,190 × $7.5/1M = $0.058831',
    )
    expect(formula).not.toContain('+ =')
  })

  it('maps raw tool outcomes into readable Chinese labels', () => {
    expect(toolOutcomeLabel('unknown')).toBe('待确认')
    expect(toolOutcomeLabel(undefined)).toBe('待确认')
    expect(toolOutcomeLabel('success')).toBe('成功')
    expect(toolOutcomeLabel('repaired')).toBe('已修复')
    expect(toolOutcomeLabel('failed')).toBe('失败')
  })
})
