import type { RequestLog, RequestStatus } from '@/types'

// ── Display helpers ──────────────────────────────────────────────

export function compactDetail(log: RequestLog): string {
  const pricing = log.modelPricing
  if (!pricing) return `模型: ${log.resolvedModel} · 缓存创建: ${formatInteger(log.cacheWriteTokens || 0)}`
  return `模型: ${log.resolvedModel} · 缓存创建: ${pricing.cacheWritePerMillion}/1M · 缓存命中: ${pricing.cacheReadPerMillion}/1M`
}

export function costFormula(log: RequestLog): string {
  const pricing = log.modelPricing
  if (!pricing) return '无计价明细'
  const terms = [
    `${formatInteger(log.inputTokens)} × $${pricing.inputPerMillion}/1M`,
    `${formatInteger(log.cacheWriteTokens || 0)} × $${pricing.cacheWritePerMillion}/1M`,
    `${formatInteger(log.cacheReadTokens || 0)} × $${pricing.cacheReadPerMillion}/1M`,
    `${formatInteger(log.outputTokens)} × $${pricing.outputPerMillion}/1M`,
  ]
  return `${terms.join(' + ')} = ${formatMoney(log.costEstimate || 0, 6)}`
}

export function toolOutcomeLabel(value?: string): string {
  if (!value || value === 'unknown') return '待确认'
  if (value === 'success' || value === 'completed' || value === 'ok') return '成功'
  if (value === 'repaired') return '已修复'
  if (value === 'rejected' || value === 'blocked') return '已拦截'
  if (value === 'failed' || value === 'error') return '失败'
  return value
}

// ── Tone / style helpers ─────────────────────────────────────────

export function rowTone(status: RequestStatus): string {
  if (status === 'error') return 'border-l-rose-400 bg-rose-50/30 hover:bg-rose-50/60 dark:bg-rose-950/20 dark:hover:bg-rose-950/30'
  if (status === 'timeout') return 'border-l-amber-400 bg-amber-50/30 hover:bg-amber-50/60 dark:bg-amber-950/20 dark:hover:bg-amber-950/30'
  return 'border-l-transparent'
}

export function providerTone(provider: string): string {
  const key = provider.toLowerCase()
  if (key.includes('mimo')) return 'border-orange-200 bg-orange-50 text-orange-700 dark:border-orange-900 dark:bg-orange-950/40 dark:text-orange-300'
  if (key.includes('deepseek')) return 'border-cyan-200 bg-cyan-50 text-cyan-700 dark:border-cyan-900 dark:bg-cyan-950/40 dark:text-cyan-300'
  if (key.includes('openai')) return 'border-emerald-200 bg-emerald-50 text-emerald-700 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-300'
  if (key.includes('anthropic')) return 'border-violet-200 bg-violet-50 text-violet-700 dark:border-violet-900 dark:bg-violet-950/40 dark:text-violet-300'
  if (key.includes('gemini')) return 'border-blue-200 bg-blue-50 text-blue-700 dark:border-blue-900 dark:bg-blue-950/40 dark:text-blue-300'
  if (key.includes('dashscope')) return 'border-amber-200 bg-amber-50 text-amber-700 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-300'
  return 'border-slate-200 bg-slate-50 text-slate-700 dark:border-slate-800 dark:bg-slate-900 dark:text-slate-300'
}

export function latencyTone(value: number): string {
  if (value >= 6000) return 'bg-rose-500'
  if (value >= 2500) return 'bg-amber-500'
  return 'bg-emerald-500'
}

// ── Label helpers ────────────────────────────────────────────────

export function protocolLabel(value?: string): string {
  if (value === 'openai-compat') return 'OpenAI-compatible'
  if (value === 'anthropic') return 'Anthropic Messages'
  return value || 'default'
}

export function clientProtocolLabel(value?: RequestLog['clientProtocol']): string {
  if (value === 'openai-chat-completions') return 'OpenAI Chat Completions'
  if (value === 'anthropic-messages') return 'Anthropic Messages'
  return '客户端协议未记录'
}

export function billingModeLabel(value?: string): string {
  if (value === 'upstream-returned') return '上游返回'
  if (value === 'upstream-returned+tool-repair') return '上游返回（含工具修复）'
  if (value === 'mixed-attempts') return '多次尝试（上游用量与本地估算）'
  if (value === 'local-estimate+retry') return '多次尝试（本地估算）'
  if (value === 'metrics-fallback') return '进程指标回退'
  return value || '本地估算'
}

export function reconciliationStatusLabel(value?: RequestLog['reconciliationStatus']): string {
  if (value === 'billable') return '可计费'
  if (value === 'partially_billable') return '部分可计费'
  if (value === 'actual_unbillable') return '实际金额待审核'
  return '仅预估'
}

export function trafficClassLabel(value?: RequestLog['trafficClass']): string {
  if (value === 'synthetic') return '合成测试'
  if (value === 'diagnostic') return '诊断'
  return '业务'
}

// ── Parsing helpers ──────────────────────────────────────────────

export function parseLogDate(value: string): Date | null {
  const date = /^\d+$/.test(value) ? new Date(Number(value)) : new Date(value)
  if (Number.isNaN(date.getTime())) return null
  return date
}

export function shortId(value: string): string {
  if (value.length <= 24) return value
  return `${value.slice(0, 18)}...${value.slice(-4)}`
}

// ── Number formatting ────────────────────────────────────────────

export function formatInteger(value: number): string {
  return Math.round(value).toLocaleString('en-US')
}

export function formatCompactTokenCount(value: number): string {
  if (value >= 1_000_000) return `${trimFixed(value / 1_000_000)}M`
  if (value >= 1_000) return `${trimFixed(value / 1_000)}K`
  return formatInteger(value)
}

export function trimFixed(value: number): string {
  return value.toFixed(1).replace(/\.0$/, '')
}

export function formatMoney(value: number, digits: number): string {
  return `$${value.toFixed(digits)}`
}

export function formatPercent(value: number): string {
  return `${value.toFixed(1)}%`
}

// ── Provider extraction ──────────────────────────────────────────

export function extractProviders(logs: RequestLog[]): string[] {
  return mergeProviderOptions([], logs)
}

export function mergeProviderOptions(
  configuredProviderIds: string[],
  logs: RequestLog[],
  selectedProvider?: string,
): string[] {
  const providers = new Map<string, string>()
  const add = (value?: string) => {
    const provider = value?.trim()
    if (provider && !providers.has(provider.toLowerCase())) {
      providers.set(provider.toLowerCase(), provider)
    }
  }

  configuredProviderIds.forEach(add)
  logs.forEach((log) => add(log.provider))
  add(selectedProvider)
  return Array.from(providers.values()).sort((left, right) => left.localeCompare(right))
}

export function clampLogPage(page: number, totalPages: number): number {
  return Math.min(Math.max(page, 1), Math.max(totalPages, 1))
}

export function displayedLogCost(log: Pick<RequestLog, 'billableCost' | 'costEstimate'>) {
  const amount = log.billableCost ?? log.costEstimate
  return amount == null ? '—' : formatMoney(amount, 6)
}
