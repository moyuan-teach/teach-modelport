import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import type { Provider } from '@/types'
import { selectPolicyProvider, type ProjectPolicyDraft } from './project-policy'

export function ProjectPolicyEditor({ value, onChange, providers }: {
  value: ProjectPolicyDraft
  onChange: (value: ProjectPolicyDraft) => void
  providers: readonly Provider[]
}) {
  const duplicateNames = new Set(
    providers
      .map((provider) => provider.displayName)
      .filter((name, index, list) => list.indexOf(name) !== index),
  )
  const providerLabel = (provider: Provider) =>
    duplicateNames.has(provider.displayName)
      ? `${provider.displayName} (${provider.id})`
      : provider.displayName

  const selectedProviderId = providers.some((provider) => provider.id === value.allowedProviders)
    ? value.allowedProviders
    : undefined

  const input = (field: keyof ProjectPolicyDraft, label: string) => (
    <div className="space-y-2" key={field}>
      <Label htmlFor={`policy-${field}`}>{label}</Label>
      <Input id={`policy-${field}`} value={String(value[field])} onChange={(event) => onChange({ ...value, [field]: event.target.value })} />
    </div>
  )
  return (
    <fieldset className="min-w-0 space-y-4 rounded-xl border border-border/75 bg-muted/15 p-4">
      <legend className="px-1 text-sm font-semibold">项目模型接入策略</legend>
      <p className="text-xs leading-5 text-muted-foreground">选择允许使用的模型和数据边界，记录后应用。默认仅允许本地执行。</p>
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-2">
          <Label htmlFor="policy-provider">选择 Provider</Label>
          <Select
            value={selectedProviderId}
            onValueChange={(selectedId) => {
              const provider = providers.find((item) => item.id === selectedId)
              if (provider) onChange(selectPolicyProvider(value, provider))
            }}
          >
            <SelectTrigger id="policy-provider">
              <SelectValue placeholder="选择已配置的 Provider" />
            </SelectTrigger>
            <SelectContent>
              {providers.map((provider) => (
                <SelectItem key={provider.id} value={provider.id}>{providerLabel(provider)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        {input('allowedModels', '允许的模型（逗号分隔）')}
        <div className="space-y-2">
          <Label htmlFor="policy-egress">模型执行范围</Label>
          <Select
            value={value.cloudEnabled ? 'cloud' : 'local'}
            onValueChange={(selected) => onChange({
              ...value, cloudEnabled: selected === 'cloud', maximumMode: selected === 'cloud' ? 'cloud_first' : 'local_strict',
            })}
          >
            <SelectTrigger id="policy-egress">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="local">仅本地：禁止云外发</SelectItem>
              <SelectItem value="cloud">允许获批云：仅限上述 Provider 和模型</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-2">
          <Label htmlFor="policy-classification">未携带分类信息时的数据类型</Label>
          <Select
            value={value.defaultClassification}
            onValueChange={(selected) => onChange({ ...value, defaultClassification: selected as ProjectPolicyDraft['defaultClassification'] })}
          >
            <SelectTrigger id="policy-classification">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="unknown">未知：保留本地限制（默认）</SelectItem>
              <SelectItem value="sensitive">敏感：保留本地限制</SelectItem>
              <SelectItem value="internal">内部：仅适用于已批准外发的项目数据</SelectItem>
              <SelectItem value="public">公开：仅适用于不包含私有数据的项目</SelectItem>
            </SelectContent>
          </Select>
        </div>
      </div>
      {value.cloudEnabled && <p className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs leading-5 text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/35 dark:text-amber-200">云调用会将请求数据发送给获批 Provider，并可能产生费用。只有明确分类为内部或公开的数据才可按此策略外发。</p>}
      <p className="text-xs leading-5 text-muted-foreground">未知和敏感请求始终仅在本地执行。需要直接复制云端客户端配置时，应为获批项目明确分类；不要把含未知或敏感数据的项目设为内部或公开。</p>
      <details className="rounded-lg border border-border/75 bg-background/70 p-3">
        <summary className="cursor-pointer text-sm font-medium">项目范围与高级边界</summary>
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          {input('organizationId', '组织标识')}{input('projectId', '项目标识')}{input('environmentId', '环境标识')}
          {input('allowedProviders', '允许的 Provider（逗号分隔）')}
          {input('allowedRegions', '允许的区域（逗号分隔）')}{input('allowedApiVersions', '允许的 API 版本（逗号分隔）')}
          {value.cloudEnabled && <div className="space-y-2">
            <Label htmlFor="policy-mode">路由模式上限</Label>
            <Select
              value={value.maximumMode}
              onValueChange={(selected) => onChange({ ...value, maximumMode: selected as ProjectPolicyDraft['maximumMode'] })}
            >
              <SelectTrigger id="policy-mode">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="local_strict">仅本地</SelectItem>
                <SelectItem value="local_first">本地优先</SelectItem>
                <SelectItem value="balanced">均衡</SelectItem>
                <SelectItem value="cloud_first">云优先</SelectItem>
              </SelectContent>
            </Select>
          </div>}
        </div>
      </details>
    </fieldset>
  )
}
