import { cn } from '@/lib/utils'
import { Card, CardContent } from '@/components/ui/card'
import { Skeleton } from './Skeleton'
import { Sparkline } from './Sparkline'
import { AnimatedNumber } from './AnimatedNumber'
import { type LucideIcon } from 'lucide-react'

interface MetricCardProps {
  title: string
  value: string | number
  description?: string
  icon?: LucideIcon
  trend?: { value: number; label: string }
  sparkline?: number[]
  loading?: boolean
  className?: string
}

export function MetricCard({
  title,
  value,
  description,
  icon: Icon,
  trend,
  sparkline,
  loading,
  className,
}: MetricCardProps) {
  return (
    <Card className={cn('@container', className)}>
      <CardContent className="p-3 @[14rem]:p-4 @[20rem]:px-5">
        {loading ? (
          <div className="space-y-3">
            <Skeleton className="h-5 w-2/3" />
            <Skeleton className="h-7 w-1/2" />
            <Skeleton className="h-4 w-3/4" />
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between gap-1">
              <p className="text-xs font-medium text-muted-foreground @[12rem]:text-sm">{title}</p>
              {Icon && <Icon aria-hidden className="size-4 shrink-0 text-primary @[14rem]:size-[18px]" />}
            </div>
            <div className="mt-2 flex items-end justify-between gap-2">
              <div className="numeric wrap-anywhere text-xl font-semibold leading-tight tracking-tight @[14rem]:text-[1.75rem]">
                {typeof value === 'number' ? <AnimatedNumber value={value} /> : value}
              </div>
              {sparkline && sparkline.length > 1 && (
                <Sparkline data={sparkline} width={74} height={28} className="hidden shrink-0 @[15rem]:block" />
              )}
            </div>
            {(description || trend) && (
              <p className="mt-2 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-xs text-muted-foreground">
                {trend && (
                  <span className={cn(
                    'rounded px-1.5 font-semibold',
                    trend.value >= 0
                      ? 'bg-emerald-500/10 text-emerald-700 dark:text-emerald-400'
                      : 'bg-red-500/10 text-red-700 dark:text-red-400',
                  )}>
                    {trend.value >= 0 ? '↑' : '↓'} {Math.abs(trend.value)}%
                  </span>
                )}
                <span className="wrap-anywhere">{trend?.label || description}</span>
              </p>
            )}
          </>
        )}
      </CardContent>
    </Card>
  )
}
