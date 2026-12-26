import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { useApiKeys, useDashboard, useLogs, useNow, useProviders, useSettings } from '@/hooks'
import { useAuthStore } from '@/stores'
import { MetricCard } from '@/components/shared/MetricCard'
import { LoadingPage } from '@/components/shared/LoadingPage'
import { ErrorState } from '@/components/shared/ErrorState'
import { EmptyState } from '@/components/shared/EmptyState'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table'
import { cn, formatNumber, formatRelativeTime, formatLatency } from '@/lib/utils'
import {
  DAY_MS,
  TREND_RANGES,
  compactModelUsageRows,
  computeTrend,
  customRangeError,
  dashboardTrendParams,
  formatChartTime,
  formatPercentValue,
  formatRate,
  formatUsd,
  rangeLabel,
  tokenBreakdownDescription,
  type ModelUsageRow,
  type TokenTrendPoint,
} from '@/features/dashboard/dashboard-data'
import { ProviderHealthPanel } from '@/features/dashboard/ProviderHealthPanel'
import { toLocalDateTimeInput } from '@/features/logs/log-view'
import type { DashboardRange } from '@/services/dashboard.service'
import type { ApiKey, Provider, RequestLog } from '@/types'
import { buildOnboardingState, nextSetupPath, setupJourneySteps, type OnboardingState } from '@/features/dashboard/onboarding'
import { apiKeyAccessForRole } from '@/features/api-keys/api-key-access'
import { apiKeyExpiryState } from '@/features/api-keys/api-key-view'
import {
  Activity,
  ArrowRight,
  Box,
  CheckCircle2,
  Circle,
  Database,
  Gauge,
  KeyRound,
  Layers,
  Loader2,
  ScrollText,
  WalletCards,
  Zap,
} from 'lucide-react'
import {
  AreaChart,
  Area,
  ComposedChart,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Legend,
  Line,
} from 'recharts'

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------

const PIE_COLORS = [
  'hsl(212 86% 48%)',
  'hsl(162 72% 38%)',
  'hsl(38 92% 50%)',
  'hsl(347 77% 56%)',
  'hsl(262 83% 62%)',
  'hsl(190 84% 42%)',
  'hsl(24 90% 54%)',
  'hsl(225 70% 58%)',
]

const TOOLTIP_STYLE = {
  contentStyle: {
    backgroundColor: 'var(--card)',
    border: '1px solid var(--border)',
    borderRadius: '8px',
    fontSize: '12px',
    boxShadow: '0 4px 12px rgba(0,0,0,0.1)',
  },
  labelStyle: { fontWeight: 600 },
}

// ---------------------------------------------------------------------------
// Sub-components
// ---------------------------------------------------------------------------

function RangeSelector({
  value,
  onChange,
  customFrom,
  customTo,
  onCustomFromChange,
  onCustomToChange,
  error,
}: {
  value: DashboardRange
  onChange: (r: DashboardRange) => void
  customFrom: string
  customTo: string
  onCustomFromChange: (v: string) => void
  onCustomToChange: (v: string) => void
  error?: string | null
}) {
  return (
    <div className="min-w-0 space-y-2">
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="仪表盘数据范围">
        <div className="grid w-full grid-cols-4 gap-1 rounded-xl border bg-card p-1 sm:w-auto">
          {TREND_RANGES.map((option) => (
            <Button
              key={option.value}
              type="button"
              size="sm"
              variant={value === option.value ? 'default' : 'ghost'}
              aria-pressed={value === option.value}
              className={cn(
                'h-9 rounded-lg px-2 text-[13px] sm:px-4',
                value === option.value && 'shadow-sm',
              )}
              onClick={() => onChange(option.value)}
            >
              {option.label}
            </Button>
          ))}
        </div>
        {value === 'custom' && (
          <div className="flex w-full flex-col gap-2 pt-1 sm:flex-row sm:items-center sm:pt-0">
            <Input
              aria-label="开始时间"
              type="datetime-local"
              value={customFrom}
              onChange={(e) => onCustomFromChange(e.target.value)}
              aria-invalid={!!error}
              aria-describedby={error ? 'dashboard-custom-range-error' : undefined}
              className="h-8 w-full text-xs sm:w-[190px]"
            />
            <span className="hidden text-xs text-muted-foreground sm:inline">至</span>
            <Input
              aria-label="结束时间"
              type="datetime-local"
              value={customTo}
              onChange={(e) => onCustomToChange(e.target.value)}
              aria-invalid={!!error}
              aria-describedby={error ? 'dashboard-custom-range-error' : undefined}
              className="h-8 w-full text-xs sm:w-[190px]"
            />
          </div>
        )}
      </div>
      {error && <p id="dashboard-custom-range-error" role="alert" className="max-w-lg text-xs text-destructive">{error}</p>}
    </div>
  )
}

function ModelDistributionCard({
  rows,
  pieData,
}: {
  rows: ModelUsageRow[]
  pieData: Array<{ name: string; value: number }>
}) {
  return (
    <Card className="h-full">
      <CardHeader className="pb-3">
        <CardTitle className="text-base">模型分布</CardTitle>
      </CardHeader>
      <CardContent className="pt-0">
        {rows.length === 0 ? (
          <EmptyState
            icon={Layers}
            title="暂无模型用量"
            description="完成首个模型请求后，这里会按真实保留用量展示模型分布。"
            className="min-h-[260px] py-8"
          />
        ) : (
          <div className="grid gap-4 2xl:grid-cols-[240px_1fr]">
            <div className="flex min-h-[220px] items-center justify-center">
              {pieData.length > 0 && (
                <ResponsiveContainer width="100%" height={220}>
                  <PieChart>
                    <Pie
                      data={pieData}
                      cx="50%"
                      cy="50%"
                      innerRadius={54}
                      outerRadius={86}
                      paddingAngle={1.2}
                      minAngle={pieData.length > 1 ? 4 : 0}
                      cornerRadius={2}
                      dataKey="value"
                      stroke="var(--card)"
                      strokeWidth={2}
                    >
                      {pieData.map((_, idx) => (
                        <Cell key={idx} fill={PIE_COLORS[idx % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip {...TOOLTIP_STYLE} />
                  </PieChart>
                </ResponsiveContainer>
              )}
            </div>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>模型</TableHead>
                  <TableHead className="text-right">请求</TableHead>
                  <TableHead className="text-right">Token</TableHead>
                  <TableHead className="text-right">费用</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((row, idx) => (
                  <TableRow key={`${row.provider}:${row.model}`}>
                    <TableCell>
                      <div className="flex min-w-0 items-start gap-2">
                        <span
                          className="mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ring-2 ring-background"
                          style={{ backgroundColor: PIE_COLORS[idx % PIE_COLORS.length] }}
                        />
                        <div className="min-w-0">
                          <div className="max-w-[220px] truncate font-mono text-xs font-medium">{row.model}</div>
                          <div className="text-xs text-muted-foreground">{row.provider}</div>
                        </div>
                      </div>
                    </TableCell>
                    <TableCell className="text-right font-mono text-sm">{formatNumber(row.requests)}</TableCell>
                    <TableCell className="text-right font-mono text-sm">{formatNumber(row.tokens)}</TableCell>
                    <TableCell className="text-right font-mono text-sm">{formatUsd(row.cost, 4)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function TokenTrendCard({ data }: { data: TokenTrendPoint[] }) {
  const hasUsage = data.some((point) => point.input + point.output + point.cacheWrite + point.cacheRead > 0)
  return (
    <Card className="h-full">
      <CardHeader className="pb-3">
        <CardTitle className="text-base">Token 使用趋势</CardTitle>
      </CardHeader>
      <CardContent className="pt-0">
        {hasUsage ? (
          <ResponsiveContainer width="100%" height={280}>
          <ComposedChart data={data}>
            <CartesianGrid strokeDasharray="3 3" className="stroke-muted" vertical={false} />
            <XAxis dataKey="time" tick={{ fontSize: 11 }} tickLine={false} axisLine={false} />
            <YAxis yAxisId="tokens" tick={{ fontSize: 11 }} tickLine={false} axisLine={false} width={54} />
            <YAxis yAxisId="rate" orientation="right" domain={[0, 100]} tick={{ fontSize: 11 }} tickLine={false} axisLine={false} width={42} />
            <Tooltip {...TOOLTIP_STYLE} />
            <Legend iconType="circle" iconSize={8} wrapperStyle={{ fontSize: 12 }} />
            <Area yAxisId="tokens" type="monotone" dataKey="input" name="Input" stroke="hsl(217 91% 60%)" fill="hsl(217 91% 60% / 0.16)" dot={false} />
            <Area yAxisId="tokens" type="monotone" dataKey="output" name="Output" stroke="hsl(142 71% 45%)" fill="hsl(142 71% 45% / 0.12)" dot={false} />
            <Area yAxisId="tokens" type="monotone" dataKey="cacheWrite" name="Cache Creation" stroke="hsl(38 92% 50%)" fill="hsl(38 92% 50% / 0.12)" dot={false} />
            <Area yAxisId="tokens" type="monotone" dataKey="cacheRead" name="Cache Read" stroke="hsl(190 70% 50%)" fill="hsl(190 70% 50% / 0.12)" dot={false} />
            <Line yAxisId="rate" type="monotone" dataKey="cacheHitRate" name="Cache Hit Rate" stroke="hsl(260 90% 65%)" strokeDasharray="5 4" strokeWidth={2} dot={false} />
          </ComposedChart>
          </ResponsiveContainer>
        ) : (
          <EmptyState
            icon={Database}
            title="暂无 Token 趋势"
            description="图表只使用后端返回的真实用量，不会用零值推断调用情况。"
            className="min-h-[280px] py-8"
          />
        )}
      </CardContent>
    </Card>
  )
}

function RecentUsageCard({ logs }: { logs: RequestLog[] }) {
  return (
    <Card className="h-full">
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-3">
        <CardTitle className="text-base">最近使用</CardTitle>
        <span className="rounded-full bg-muted px-2.5 py-1 text-xs text-muted-foreground">近 {logs.length} 条</span>
      </CardHeader>
      <CardContent className="p-0">
        {logs.length === 0 ? (
          <div className="flex h-40 items-center justify-center text-sm text-muted-foreground">暂无请求记录</div>
        ) : (
          <div className="divide-y border-y">
            {logs.slice(0, 5).map((log) => (
              <div key={log.id} className="flex items-center justify-between gap-4 px-4 py-3 transition-colors hover:bg-muted/25">
                <div className="flex min-w-0 items-center gap-3">
                  <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600">
                    <Box className="h-4 w-4" />
                  </div>
                  <div className="min-w-0">
                    <p className="truncate font-mono text-sm font-medium">{log.resolvedModel || log.model}</p>
                    <p className="text-xs text-muted-foreground">{formatRelativeTime(log.timestamp)}</p>
                  </div>
                </div>
                <div className="shrink-0 text-right">
                  <p className="font-mono text-sm font-semibold text-emerald-600">{formatUsd(log.costEstimate || 0, 4)}</p>
                  <p className="text-xs text-muted-foreground">{formatNumber(log.totalTokens || 0)} tokens</p>
                </div>
              </div>
            ))}
          </div>
        )}
        <Button asChild variant="ghost" className="h-11 w-full rounded-none text-primary">
          <Link to="/logs">
            查看全部
            <ArrowRight className="h-4 w-4" />
          </Link>
        </Button>
      </CardContent>
    </Card>
  )
}

function QuickActionsCard() {
  const role = useAuthStore((state) => state.currentUser?.role)
  const access = apiKeyAccessForRole(role)
  const actions = [
    ...(access.canCreate || access.canEdit ? [{
      to: '/api-keys',
      icon: KeyRound,
      title: access.isAdmin ? '创建 API 密钥' : access.canCreate ? '创建我的密钥' : '管理我的密钥',
      desc: access.isAdmin ? '签发受限 API 密钥' : '只管理当前账号自己的密钥',
    }] : []),
    { to: '/logs', icon: ScrollText, title: '查看使用记录', desc: '排查错误、成本和延迟' },
    {
      to: '/models',
      icon: Layers,
      title: access.isAdmin ? '管理模型路由' : '查看模型目录',
      desc: access.isAdmin ? '检查供应商和别名' : '复制当前可用模型名',
    },
  ]

  return (
    <Card className="h-full">
      <CardHeader className="pb-3">
        <CardTitle className="text-base">快捷操作</CardTitle>
      </CardHeader>
      <CardContent className="divide-y border-y p-0">
        {actions.map((action) => {
          const Icon = action.icon
          return (
            <Link
              key={action.to}
              to={action.to}
              className="flex items-center justify-between gap-4 px-4 py-3.5 transition-colors hover:bg-muted/35"
            >
              <div className="flex min-w-0 items-center gap-3">
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
                  <Icon className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <p className="truncate text-sm font-medium">{action.title}</p>
                  <p className="text-xs text-muted-foreground">{action.desc}</p>
                </div>
              </div>
              <ArrowRight className="h-4 w-4 shrink-0 text-muted-foreground" />
            </Link>
          )
        })}
      </CardContent>
    </Card>
  )
}

function PersonalDashboard({
  username,
  providers,
  logs,
  apiKeys,
  selectedApiKeyId,
  onSelectApiKey,
  catalogRefreshing,
}: {
  username?: string
  providers: Provider[]
  logs: RequestLog[]
  apiKeys: ApiKey[]
  selectedApiKeyId: string
  onSelectApiKey: (apiKeyId: string) => void
  catalogRefreshing: boolean
}) {
  const models = new Set(providers.flatMap((provider) => provider.models)).size
  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">我的工作台</h1>
        <p className="text-sm text-muted-foreground">
          {username ? `${username}，` : ''}这里仅展示你的请求记录，以及所选密钥当前可访问的模型目录。
        </p>
      </div>
      <Card>
        <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
          <div>
            <p className="text-sm font-medium">模型目录使用的 API Key</p>
            <p className="mt-1 text-xs text-muted-foreground">服务端会应用该密钥的模型、Provider 与项目策略；IP 限制由实际客户端验证。</p>
          </div>
          {apiKeys.length > 0 ? (
            <Select value={selectedApiKeyId} onValueChange={onSelectApiKey}>
              <SelectTrigger className="w-full sm:w-[300px]" aria-label="选择工作台模型目录的 API 密钥">
                <SelectValue placeholder="选择 API Key" />
              </SelectTrigger>
              <SelectContent>
                {apiKeys.map((key) => (
                  <SelectItem key={key.id} value={key.id}>
                    {key.name}（{key.keyPreview || key.keyPrefix}）
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : (
            <Button asChild size="sm" variant="outline"><Link to="/api-keys">创建或检查密钥</Link></Button>
          )}
        </CardContent>
      </Card>
      <div className="grid gap-3 sm:grid-cols-2">
        <Card>
          <CardContent className="flex items-center gap-3 p-5">
            <div className="flex h-11 w-11 items-center justify-center rounded-lg bg-primary/10 text-primary">
              <Layers className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm text-muted-foreground">所选密钥可访问模型</p>
              {catalogRefreshing ? (
                <p className="mt-1 flex items-center gap-2 text-sm font-medium text-primary" role="status">
                  <Loader2 className="h-4 w-4 animate-spin" />正在重新验证权限…
                </p>
              ) : (
                <>
                  <p className="text-2xl font-semibold">{formatNumber(models)}</p>
                  <p className="text-xs text-muted-foreground">由服务端按密钥与项目策略计算</p>
                </>
              )}
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center gap-3 p-5">
            <div className="flex h-11 w-11 items-center justify-center rounded-lg bg-emerald-500/10 text-emerald-600">
              <ScrollText className="h-5 w-5" />
            </div>
            <div>
              <p className="text-sm text-muted-foreground">已加载的最近记录</p>
              <p className="text-2xl font-semibold">{formatNumber(logs.length)}</p>
              <p className="text-xs text-muted-foreground">不包含其他用户的调用或管理活动</p>
            </div>
          </CardContent>
        </Card>
      </div>
      <div className="grid gap-5 lg:grid-cols-2">
        <QuickActionsCard />
        <RecentUsageCard logs={logs} />
      </div>
    </div>
  )
}

function renderStepDetail(detail: string) {
  const scopeToken = 'org_local/prj_default/env_default'
  if (!detail.includes(scopeToken)) return detail
  const [before, after] = detail.split(scopeToken)
  return (
    <>
      {before}
      <code className="wrap-anywhere rounded bg-muted/60 px-1 py-0.5 font-mono text-xs text-foreground">
        {scopeToken}
      </code>
      {after}
    </>
  )
}

function OnboardingChecklist({ state }: { state: OnboardingState }) {
  const steps = setupJourneySteps(state)
  const [expanded, setExpanded] = useState(true)
  const done = steps.filter((step) => step.complete).length
  const percent = Math.round(done / steps.length * 100)
  return (
    <Card className="overflow-hidden border-primary/30 bg-primary/[0.025]">
      <CardHeader className="border-b pb-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <CardTitle className="text-base">完成首次受治理请求</CardTitle>
            <p className="mt-1 text-sm text-muted-foreground">
              已完成 {done} / {steps.length} 步。保存配置后，还需检查凭证和连接状态。
            </p>
          </div>
          <div className="flex items-center gap-2">
            <Button size="sm" variant="ghost" aria-expanded={expanded} aria-controls="setup-steps" onClick={() => setExpanded(!expanded)}>
              {expanded ? '收起步骤' : '展开步骤'}
            </Button>
            <Button asChild size="sm"><Link to={nextSetupPath(state)}>继续接入</Link></Button>
          </div>
        </div>
        <div
          className="mt-3 h-1.5 overflow-hidden rounded-full bg-primary/10"
          role="progressbar"
          aria-label="接入进度"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
        >
          <div className="h-full rounded-full bg-primary transition-[width]" style={{ width: `${percent}%` }} />
        </div>
      </CardHeader>
      <CardContent id="setup-steps" hidden={!expanded} className="grid gap-px bg-border p-0 sm:grid-cols-2 xl:grid-cols-4">
        {steps.map((step, index) => (
          <Link
            key={step.id}
            to={`${step.to}?setup=1`}
            className="group flex min-w-0 items-start gap-2 bg-card p-3 transition-colors hover:bg-accent sm:p-4"
          >
            {step.complete
              ? <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" />
              : <Circle className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />}
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium">{index + 1}. {step.title}</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">{renderStepDetail(step.detail)}</p>
            </div>
            <ArrowRight className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
          </Link>
        ))}
      </CardContent>
    </Card>
  )
}

function OperationalStat({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <div className="min-w-0 bg-card px-3 py-3 sm:px-5 sm:py-4">
      <p className="text-xs font-medium text-muted-foreground">{label}</p>
      <p className="mt-1 wrap-anywhere font-mono text-base font-semibold sm:text-lg" title={value}>{value}</p>
      <p className="mt-1 wrap-anywhere text-xs text-muted-foreground" title={detail}>{detail}</p>
    </div>
  )
}

// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------

export function DashboardPage() {
  const currentUser = useAuthStore((state) => state.currentUser)
  const isAdmin = currentUser?.role === 'admin'
  const catalogNow = useNow()
  const [selectedCatalogKeyId, setSelectedCatalogKeyId] = useState('')
  const [trendRange, setTrendRange] = useState<DashboardRange>('1d')
  const [customFrom, setCustomFrom] = useState(() => toLocalDateTimeInput(Date.now() - DAY_MS))
  const [customTo, setCustomTo] = useState(() => toLocalDateTimeInput(Date.now()))

  const dashboardParams = useMemo(
    () => dashboardTrendParams(trendRange, customFrom, customTo),
    [customFrom, customTo, trendRange],
  )
  const rangeError = useMemo(
    () => customRangeError(trendRange, customFrom, customTo),
    [customFrom, customTo, trendRange],
  )
  const { data: stats, isLoading, isFetching, error, refetch, dataUpdatedAt } = useDashboard(dashboardParams, isAdmin)
  const {
    data: apiKeys = [],
    isLoading: apiKeysLoading,
    isFetching: apiKeysFetching,
    error: apiKeysError,
    refetch: refetchApiKeys,
  } = useApiKeys(!isAdmin)
  const usableApiKeys = useMemo(() => apiKeys.filter((key) => (
    key.status === 'active'
    && apiKeyExpiryState(key, catalogNow) !== 'expired'
    && (!key.ipRestricted || (key.allowedIps?.length ?? 0) > 0)
  )), [apiKeys, catalogNow])
  const activeCatalogKeyId = usableApiKeys.some((key) => key.id === selectedCatalogKeyId)
    ? selectedCatalogKeyId
    : usableApiKeys[0]?.id ?? ''
  const {
    data: logsData,
    isLoading: logsLoading,
    error: logsError,
    refetch: refetchLogs,
  } = useLogs(undefined, 1, 5)
  const {
    data: providers = [],
    isLoading: providersLoading,
    isFetching: providersFetching,
    error: providersError,
    refetch: refetchProviders,
  } = useProviders(isAdmin ? undefined : activeCatalogKeyId, isAdmin || Boolean(activeCatalogKeyId))
  const { data: settings } = useSettings(isAdmin)

  const onboarding = useMemo(() => stats ? buildOnboardingState({
    providers,
    settings,
    stats,
  }) : null, [providers, settings, stats])

  // ---- Derived / memoized data ----

  const requestTrend = useMemo(
    () => (stats ? computeTrend(stats.requestTimeSeries) : 0),
    [stats],
  )

  const chartData = useMemo(() => {
    if (!stats) return []
    return stats.requestTimeSeries.map((p, i) => ({
      time: formatChartTime(p.timestamp, stats.trendRange?.bucketMs),
      requests: p.value,
      errors: stats.errorTimeSeries[i]?.value ?? 0,
    }))
  }, [stats])

  const sparklineRequests = useMemo(
    () => stats?.requestTimeSeries.map((p) => p.value) ?? [],
    [stats],
  )

  const successSparkline = useMemo(() => {
    if (!stats) return []
    return stats.requestTimeSeries.flatMap((p, i) => {
      const errors = stats.errorTimeSeries[i]?.value
      if (!p.value || errors == null) return []
      return [Math.round(((p.value - errors) / p.value) * 100)]
    })
  }, [stats])

  const modelUsageRows = useMemo(
    () => compactModelUsageRows(stats?.modelUsage ?? []),
    [stats?.modelUsage],
  )

  const modelPieData = useMemo(
    () => modelUsageRows.map((row) => ({
      name: row.model,
      value: row.tokens || row.requests,
    })),
    [modelUsageRows],
  )

  const tokenTrendData = useMemo(() => {
    if (!stats) return []
    return stats.tokenTimeSeries.map((point) => ({
      time: formatChartTime(point.timestamp, stats.trendRange?.bucketMs),
      input: point.inputTokens,
      output: point.outputTokens,
      cacheWrite: point.cacheWriteTokens,
      cacheRead: point.cacheReadTokens,
      cacheHitRate: point.cacheHitRate,
    }))
  }, [stats])

  // ---- Loading / Error ----

  if (!isAdmin) {
    if (
      apiKeysLoading
      || logsLoading
    ) {
      return <LoadingPage />
    }
    const personalError = apiKeysError || logsError || providersError
    if (personalError) {
      return (
        <ErrorState
          message="个人工作台数据加载失败；为避免把旧权限显示为当前状态，已停止展示缓存数据。"
          onRetry={() => {
            void Promise.all([refetchApiKeys(), refetchLogs(), refetchProviders()])
          }}
        />
      )
    }
    return (
      <PersonalDashboard
        username={currentUser?.username}
        providers={providers}
        logs={logsData?.logs ?? []}
        apiKeys={usableApiKeys}
        selectedApiKeyId={activeCatalogKeyId}
        onSelectApiKey={setSelectedCatalogKeyId}
        catalogRefreshing={apiKeysFetching || providersLoading || providersFetching}
      />
    )
  }

  if (error && !stats) {
    return (
      <ErrorState
        message="仪表盘数据加载失败，请检查网络后重试。"
        onRetry={() => refetch()}
      />
    )
  }

  if (isLoading || !stats) {
    return <LoadingPage />
  }

  const summary = stats.rangeSummary
  const summaryInputTokens = summary?.totalInputTokens ?? stats.todayInputTokens ?? 0
  const summaryOutputTokens = summary?.totalOutputTokens ?? stats.todayOutputTokens ?? 0
  const summaryCacheWriteTokens = summary?.totalCacheWriteTokens ?? stats.todayCacheWriteTokens ?? 0
  const summaryCacheReadTokens = summary?.totalCacheReadTokens ?? stats.todayCacheReadTokens ?? 0
  const summaryTokens = summary?.totalTokens
    ?? summaryInputTokens + summaryOutputTokens + summaryCacheWriteTokens + summaryCacheReadTokens
  const summaryCost = summary?.totalCostEstimate ?? stats.todayCostEstimate ?? 0
  const rangeSuccessRate = summary.totalRequests > 0
    ? (summary.successRequests / summary.totalRequests) * 100
    : null
  const billedInputTokens = summaryInputTokens + summaryCacheWriteTokens + summaryCacheReadTokens
  const cacheHitRate = billedInputTokens > 0 ? (summaryCacheReadTokens / billedInputTokens) * 100 : 0

  const summaryTokenDesc = tokenBreakdownDescription(
    summaryInputTokens,
    summaryOutputTokens,
    summaryCacheWriteTokens,
    summaryCacheReadTokens,
  )

  const rangeName = rangeLabel(stats.trendRange?.range ?? trendRange)
  const updatedAt = dataUpdatedAt
    ? new Date(dataUpdatedAt).toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false })
    : '—'
  const dataSourceLabel = stats.rangeDataSource === 'relational-ledger'
    ? '关系账本'
    : '暂无数据'
  const hasRequestTrend = chartData.some((point) => point.requests > 0 || point.errors > 0)

  // ---- Render ----

  return (
    <div className="space-y-5">
      {/* ---------------------------------------------------------------- */}
      {/* Header                                                           */}
      {/* ---------------------------------------------------------------- */}
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">仪表盘</h1>
          <p className="mt-1.5 text-sm leading-6 text-muted-foreground">
            先判断网关是否可用，再定位异常、成本与路由变化。
          </p>
          <p className="mt-1 text-xs text-muted-foreground" aria-live="polite">
            {isFetching ? '正在刷新…' : `更新于 ${updatedAt}`} · 数据源：{dataSourceLabel}
          </p>
        </div>
        <RangeSelector
          value={trendRange}
          onChange={setTrendRange}
          customFrom={customFrom}
          customTo={customTo}
          onCustomFromChange={setCustomFrom}
          onCustomToChange={setCustomTo}
          error={rangeError}
        />
      </div>

      {(stats.rangeDataEstimated || stats.rangeDataAtRetentionLimit) && (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border bg-muted/30 px-3 py-2 text-xs text-muted-foreground">
          {stats.rangeDataEstimated && (
            <Badge variant="outline">进程指标估算</Badge>
          )}
          {stats.rangeDataEstimated && (
            <span>当前没有持久化用量记录，范围统计来自本次进程启动后的指标。</span>
          )}
          {stats.rangeDataAtRetentionLimit && (
            <>
              <Badge variant="secondary">已达保留上限</Badge>
              <span>更早的用量记录可能已被轮转，长时间范围仅覆盖当前保留窗口。</span>
            </>
          )}
        </div>
      )}

      {/* ---------------------------------------------------------------- */}
      {/* Metric Cards                                                     */}
      {/* ---------------------------------------------------------------- */}
      <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
        <MetricCard
          title={`${rangeName}请求`}
          value={formatNumber(summary.totalRequests)}
          icon={Activity}
          sparkline={sparklineRequests}
          trend={summary.totalRequests > 0 ? { value: requestTrend, label: '较范围前半段' } : undefined}
          description={summary.totalRequests === 0 ? '当前范围暂无调用' : undefined}
        />
        <MetricCard
          title={`${rangeName}成功率`}
          value={rangeSuccessRate === null ? '—' : `${rangeSuccessRate.toFixed(1)}%`}
          icon={Gauge}
          sparkline={successSparkline}
          description={rangeSuccessRate === null
            ? '没有请求，不能推断成功率'
            : `${formatNumber(summary.totalRequests - summary.successRequests)} 次异常`}
        />
        <MetricCard
          title={`${rangeName}估算费用`}
          value={formatUsd(summaryCost, 4)}
          icon={WalletCards}
          description="运维估算，不等同于 Provider 账单"
        />
        <MetricCard
          title="今日平均延迟"
          value={stats.totalRequests > 0 ? formatLatency(stats.avgLatencyMs) : '—'}
          icon={Zap}
          description="UTC 零点以来的业务请求"
        />
      </div>

      {currentUser?.role === 'admin' && onboarding && !onboarding.complete && (
        <OnboardingChecklist state={onboarding} />
      )}

      <section aria-label="补充运行指标" className="overflow-hidden rounded-xl border bg-card">
        <div className="grid grid-cols-2 gap-px bg-border lg:grid-cols-4">
          <OperationalStat label={`${rangeName} Token`} value={formatNumber(summaryTokens)} detail={summaryTokenDesc} />
          <OperationalStat label="范围吞吐" value={`${formatRate(summary?.rpm ?? 0)} RPM`} detail={`${formatRate(summary?.tpm ?? 0)} TPM`} />
          <OperationalStat label="客户端密钥" value={`${formatNumber(stats.apiKeysActive ?? 0)} / ${formatNumber(stats.apiKeysTotal ?? 0)}`} detail="启用 / 总数" />
          <OperationalStat label="缓存命中" value={formatPercentValue(cacheHitRate)} detail={`读 ${formatNumber(summaryCacheReadTokens)} Token`} />
        </div>
      </section>

      <ProviderHealthPanel providers={stats.providerHealth} updatedAt={dataUpdatedAt} />

      {/* ---------------------------------------------------------------- */}
      {/* Full-width request volume chart                                  */}
      {/* ---------------------------------------------------------------- */}
      <Card>
        <CardHeader className="pb-2">
          <CardTitle className="text-base">
            请求量趋势（{rangeName}）
          </CardTitle>
        </CardHeader>
        <CardContent>
          {hasRequestTrend ? (
            <ResponsiveContainer width="100%" height={320}>
            <AreaChart data={chartData}>
              <defs>
                <linearGradient id="requestGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--primary)" stopOpacity={0.3} />
                  <stop offset="100%" stopColor="var(--primary)" stopOpacity={0.02} />
                </linearGradient>
                <linearGradient id="errorGradient" x1="0" y1="0" x2="0" y2="1">
                  <stop offset="0%" stopColor="var(--destructive)" stopOpacity={0.25} />
                  <stop offset="100%" stopColor="var(--destructive)" stopOpacity={0.02} />
                </linearGradient>
              </defs>
              <CartesianGrid strokeDasharray="3 3" className="stroke-muted" vertical={false} />
              <XAxis
                dataKey="time"
                className="text-xs"
                tick={{ fontSize: 11 }}
                tickLine={false}
                axisLine={false}
              />
              <YAxis
                className="text-xs"
                tick={{ fontSize: 11 }}
                tickLine={false}
                axisLine={false}
                width={50}
              />
              <Tooltip {...TOOLTIP_STYLE} />
              <Area
                type="monotone"
                dataKey="requests"
                name="请求"
                stroke="var(--primary)"
                strokeWidth={2}
                fill="url(#requestGradient)"
                dot={false}
                activeDot={{ r: 4, strokeWidth: 2 }}
              />
              <Area
                type="monotone"
                dataKey="errors"
                name="错误"
                stroke="var(--destructive)"
                strokeWidth={1.5}
                fill="url(#errorGradient)"
                dot={false}
                activeDot={{ r: 3, strokeWidth: 2 }}
              />
            </AreaChart>
            </ResponsiveContainer>
          ) : (
            <EmptyState
              icon={Activity}
              title="当前范围暂无请求"
              description="发送首个请求后，这里会展示真实请求与错误趋势。"
              className="min-h-[320px] py-10"
            />
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 xl:grid-cols-2">
        <ModelDistributionCard rows={modelUsageRows} pieData={modelPieData} />
        <TokenTrendCard data={tokenTrendData} />
      </div>

      <div className="grid gap-4 xl:grid-cols-[2fr_1fr]">
        <RecentUsageCard logs={logsData?.logs ?? []} />
        <QuickActionsCard />
      </div>
    </div>
  )
}
