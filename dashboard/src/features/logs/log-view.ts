import type { LogFilters, RequestStatus, StreamMode, ToolUseMode } from '@/types'

// ── Time range helpers ───────────────────────────────────────────

export type TimeRange = '1h' | '6h' | '24h' | '7d'

export const TIME_RANGE_MS: Record<TimeRange, number> = {
  '1h': 60 * 60 * 1000,
  '6h': 6 * 60 * 60 * 1000,
  '24h': 24 * 60 * 60 * 1000,
  '7d': 7 * 24 * 60 * 60 * 1000,
}

export function timeRangeToDates(
  range: TimeRange,
  nowMs = Date.now(),
): { dateFrom: string; dateTo: string } {
  return {
    dateFrom: toLocalDateTimeInput(nowMs - TIME_RANGE_MS[range]),
    dateTo: toLocalDateTimeInput(nowMs),
  }
}

export function toLocalDateTimeInput(timestamp: number): string {
  const date = new Date(timestamp)
  const localDate = new Date(date.getTime() - date.getTimezoneOffset() * 60_000)
  return localDate.toISOString().slice(0, 16)
}

// ── Shareable view state ─────────────────────────────────────────

const LOG_STATUSES = new Set<RequestStatus>(['success', 'error', 'timeout'])
const STREAM_MODES = new Set<StreamMode>(['stream', 'non-stream'])
const TOOL_USE_MODES = new Set<ToolUseMode>(['requested', 'not-requested'])
const TRAFFIC_CLASSES = new Set(['business', 'synthetic', 'diagnostic'])
export const LOG_PAGE_SIZES = [20, 50, 100, 200]

export function logViewStateFromSearchParams(
  params: URLSearchParams,
  nowMs = Date.now(),
): {
  filters: LogFilters
  page: number
  pageSize: number
} {
  const status = params.get('status') as RequestStatus | null
  const stream = params.get('stream') as StreamMode | null
  const toolUse = params.get('toolUse') as ToolUseMode | null
  const trafficClass = params.get('trafficClass')
  const page = positiveInteger(params.get('page')) ?? 1
  const requestedPageSize = positiveInteger(params.get('pageSize')) ?? 50
  const hasExplicitDateRange = params.has('dateFrom') || params.has('dateTo')
  const dateRange = hasExplicitDateRange
    ? {
        dateFrom: dateParamToLocalInput(params.get('dateFrom')),
        dateTo: dateParamToLocalInput(params.get('dateTo')),
      }
    : timeRangeToDates('24h', nowMs)

  return {
    filters: compactFilters({
      ...dateRange,
      search: params.get('search') || undefined,
      provider: params.get('provider') || undefined,
      model: params.get('model') || undefined,
      userId: params.get('userId') || undefined,
      apiKeyId: params.get('apiKeyId') || undefined,
      username: params.get('username') || undefined,
      group: params.get('group') || undefined,
      status: status && LOG_STATUSES.has(status) ? status : undefined,
      stream: stream && STREAM_MODES.has(stream) ? stream : undefined,
      toolUse: toolUse && TOOL_USE_MODES.has(toolUse) ? toolUse : undefined,
      trafficClass: trafficClass && TRAFFIC_CLASSES.has(trafficClass)
        ? trafficClass as LogFilters['trafficClass']
        : undefined,
    }),
    page,
    pageSize: LOG_PAGE_SIZES.includes(requestedPageSize) ? requestedPageSize : 50,
  }
}

export function logViewSearchParams(filters: LogFilters, page: number, pageSize: number): URLSearchParams {
  const params = new URLSearchParams()
  const append = (name: string, value?: string) => {
    const normalized = value?.trim()
    if (normalized) params.set(name, normalized)
  }

  append('search', filters.search)
  append('provider', filters.provider)
  append('model', filters.model)
  append('userId', filters.userId)
  append('apiKeyId', filters.apiKeyId)
  append('username', filters.username)
  append('group', filters.group)
  append('status', filters.status)
  append('stream', filters.stream)
  append('toolUse', filters.toolUse)
  append('trafficClass', filters.trafficClass)
  appendDateParam(params, 'dateFrom', filters.dateFrom)
  appendDateParam(params, 'dateTo', filters.dateTo)
  if (page > 1) params.set('page', String(Math.trunc(page)))
  if (pageSize !== 50 && LOG_PAGE_SIZES.includes(pageSize)) params.set('pageSize', String(pageSize))
  return params
}

function compactFilters(filters: LogFilters): LogFilters {
  return Object.fromEntries(
    Object.entries(filters).filter(([, value]) => value !== undefined && value !== ''),
  ) as LogFilters
}

function positiveInteger(value: string | null): number | null {
  if (!value) return null
  const parsed = Number(value)
  return Number.isSafeInteger(parsed) && parsed > 0 ? parsed : null
}

function dateParamToLocalInput(value: string | null): string | undefined {
  if (!value) return undefined
  const timestamp = /^\d+$/.test(value) ? Number(value) : new Date(value).getTime()
  const year = new Date(timestamp).getFullYear()
  return year >= 1 && year <= 9999 ? toLocalDateTimeInput(timestamp) : undefined
}

function appendDateParam(params: URLSearchParams, name: string, value?: string) {
  if (!value) return
  const timestamp = new Date(value).getTime()
  if (Number.isFinite(timestamp)) params.set(name, String(timestamp))
}

export function reversedLogRange({ dateFrom, dateTo }: LogFilters) {
  return Boolean(dateFrom && dateTo && new Date(dateFrom).getTime() > new Date(dateTo).getTime())
}
