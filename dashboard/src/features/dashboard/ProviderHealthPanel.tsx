import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { ArrowRight, ChevronDown, Search, Server } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { cn, formatLatency, formatNumber } from '@/lib/utils'
import type { DashboardStats } from '@/types'
import { formatPercentValue, formatUsd, providerTokens } from './dashboard-data'
import { providerHealthRows, providerLogPath } from './provider-health'

const PREVIEW_COUNT = 5

export function ProviderHealthPanel({ providers, updatedAt }: {
  providers: DashboardStats['providerHealth']
  updatedAt: number
}) {
  const [query, setQuery] = useState('')
  const [issuesOnly, setIssuesOnly] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const rows = useMemo(() => providerHealthRows(providers), [providers])
  const issues = rows.filter((row) => row.needsAttention)
  const keyword = query.trim().toLowerCase()
  const matches = (issuesOnly ? issues : rows).filter(({ provider }) =>
    provider.displayName.toLowerCase().includes(keyword) || provider.providerId.toLowerCase().includes(keyword),
  )
  const visible = expanded ? matches : matches.slice(0, PREVIEW_COUNT)

  return (
    <Card role="region" aria-label="上游渠道状态" className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 p-4 sm:px-5">
        <div>
          <h2 className="flex flex-wrap items-center gap-2 font-semibold">
            <Server className="size-4 text-primary" aria-hidden />
            上游渠道状态
            <span className="text-xs font-normal text-muted-foreground">共 {rows.length} 个</span>
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">异常优先。用量从今日 UTC 零点起统计，仅含业务请求。</p>
        </div>
        <Button asChild size="sm" variant="outline"><Link to="/models">管理模型与渠道</Link></Button>
      </div>
      {rows.length > 0 && (
        <div className="flex flex-wrap items-center gap-3 border-y bg-muted/30 px-4 py-2.5 sm:px-5">
          <div className="flex items-center gap-1" role="group" aria-label="渠道状态筛选">
            <Button size="sm" variant={issuesOnly ? 'ghost' : 'default'} aria-pressed={!issuesOnly}
              onClick={() => { setIssuesOnly(false); setExpanded(false) }}>全部渠道</Button>
            <Button size="sm" variant={issuesOnly ? 'default' : 'ghost'} aria-pressed={issuesOnly}
              onClick={() => { setIssuesOnly(true); setExpanded(false) }}>
              需关注
              <span className={cn('font-mono', !issuesOnly && issues.length > 0 && 'text-destructive')}>{issues.length}</span>
            </Button>
          </div>
          <div className="relative w-full sm:ml-auto sm:w-60">
            <Search className="pointer-events-none absolute left-3 top-2.5 size-4 text-muted-foreground" aria-hidden />
            <Input type="search" className="bg-card pl-9" aria-label="搜索渠道名称或 ID" placeholder="搜索渠道名称或 ID"
              value={query} onChange={(event) => { setQuery(event.target.value); setExpanded(false) }} />
          </div>
        </div>
      )}
      <p className="sr-only" aria-live="polite">匹配 {matches.length} 个渠道，显示 {visible.length} 个</p>
      {matches.length === 0 ? (
        <div className="space-y-3 p-6 text-center text-sm text-muted-foreground">
          <p>{!rows.length ? '尚未接入上游渠道' : !keyword ? '当前没有需要关注的渠道' : '没有匹配的渠道'}</p>
          {rows.length > 0 && (
            <Button variant="outline" size="sm" onClick={() => { setQuery(''); setIssuesOnly(false) }}>查看全部渠道</Button>
          )}
        </div>
      ) : (
        <ul id="provider-health-rows" className="divide-y">
          {visible.map(({ provider, status, detail, needsAttention }) => {
            const hasUsage = provider.requestsTotal > 0
            const tokens = providerTokens(provider)
            const metrics = [
              ['请求', formatNumber(provider.requestsTotal)],
              ['成功率', hasUsage ? formatPercentValue(provider.successRate) : '—'],
              ['平均延迟', hasUsage ? formatLatency(provider.avgLatencyMs) : '—'],
              ['Token', tokens == null ? '—' : formatNumber(tokens)],
              ['预估费用', provider.costEstimateUsdTotal == null ? '—' : formatUsd(provider.costEstimateUsdTotal)],
            ]
            return (
              <li key={provider.providerId} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-3 px-4 py-3.5 transition-colors hover:bg-muted/25 sm:px-5 xl:grid-cols-[minmax(0,1.05fr)_minmax(0,1.85fr)_auto]">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <p className="wrap-anywhere text-sm font-semibold">{provider.displayName}</p>
                    <Badge className="shrink-0" variant={provider.status === 'down' ? 'destructive' : needsAttention ? 'warning' : 'success'}>{status}</Badge>
                  </div>
                  <p className="mt-1 wrap-anywhere text-xs text-muted-foreground">
                    <span className="font-mono">{provider.providerId}</span> · {detail}
                  </p>
                </div>
                <dl className="col-span-2 row-start-2 grid min-w-0 grid-cols-3 gap-3 sm:grid-cols-5 xl:col-span-1 xl:row-auto">
                  {metrics.map(([label, value]) => (
                    <div key={label} className="min-w-0">
                      <dt className="text-xs text-muted-foreground">{label}</dt>
                      <dd className="mt-1 wrap-anywhere font-mono text-sm font-medium">{value}</dd>
                    </div>
                  ))}
                </dl>
                <Button asChild size="sm" variant="outline" className="col-start-2 row-start-1 justify-self-end px-2 xl:col-start-auto xl:row-auto sm:px-3">
                  <Link to={providerLogPath(provider.providerId, updatedAt)} aria-label={`查看 ${provider.displayName} 的今日业务日志`}>
                    查看日志 <ArrowRight aria-hidden />
                  </Link>
                </Button>
              </li>
            )
          })}
        </ul>
      )}
      {matches.length > PREVIEW_COUNT && (
        <div className="border-t">
          <Button variant="ghost" className="h-11 w-full rounded-none text-primary" aria-expanded={expanded}
            aria-controls="provider-health-rows" onClick={() => setExpanded(!expanded)}>
            {expanded ? '收起' : `展开其余 ${matches.length - PREVIEW_COUNT} 个渠道`}
            <ChevronDown className={cn('transition-transform', expanded && 'rotate-180')} aria-hidden />
          </Button>
        </div>
      )}
    </Card>
  )
}
