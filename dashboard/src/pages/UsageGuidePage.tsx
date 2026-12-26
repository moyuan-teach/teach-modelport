import { copyToClipboard } from '@/lib/utils'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import {
  ArrowRight,
  AlertTriangle,
  Boxes,
  Copy,
  KeyRound,
  Scale,
  ScrollText,
  Terminal,
  Users,
} from 'lucide-react'
import { toast } from 'sonner'
import { useAliases, useApiKeys, useNow, useProviders, useSettings } from '@/hooks'
import { useAuthStore } from '@/stores'
import { PageHeader } from '@/components/shared/PageHeader'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { availableModelOptions, preferredAvailableModel } from '@/features/models/available-models'
import { apiKeyExpiryState } from '@/features/api-keys/api-key-view'
import { buildClientProfiles } from '@/features/client-profiles/client-profiles'
import { setupAllowsCopy, useClientSetup } from '@/features/client-profiles/client-setup'
import { ClientSetupStatus } from '@/features/client-profiles/ClientSetupStatus'

function CodeBlock({ children, copyLabel, protocol, copyDisabled = false }: {
  children: string
  copyLabel: string
  protocol: string
  copyDisabled?: boolean
}) {
  const copy = async () => {
    try {
      if (!await copyToClipboard(children)) throw new Error('复制失败')
      toast.success(`${copyLabel}已复制`)
    } catch {
      toast.error('复制失败，请手动选择文本')
    }
  }

  return (
    <div className="min-w-0 overflow-hidden rounded-lg bg-slate-950 text-slate-100">
      <div className="flex items-center justify-between gap-2 border-b border-white/10 bg-slate-900 px-3 py-2">
        <span className="font-mono text-xs text-teal-200">{protocol}</span>
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="shrink-0 border border-white/15 bg-white/10 text-slate-100 hover:bg-white/20 hover:text-white"
          onClick={() => void copy()}
          disabled={copyDisabled}
          aria-label={`复制${copyLabel}`}
        >
          <Copy className="h-3.5 w-3.5" />
          复制
        </Button>
      </div>
      <pre tabIndex={0} aria-label={copyLabel} className="max-h-[min(60dvh,24rem)] overflow-auto whitespace-pre-wrap p-3 font-mono text-[13px] leading-6 sm:whitespace-pre focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-teal-400 sm:p-4">
        <code>{children}</code>
      </pre>
    </div>
  )
}

function GuideStep({
  index,
  title,
  description,
  to,
}: {
  index: number
  title: string
  description: string
  to: string
}) {
  const content = (
    <>
      <div className="flex items-center gap-2">
        <span className="font-mono text-sm font-semibold text-primary">0{index}</span>
        <span className="font-semibold">{title}</span>
        <ArrowRight className="ml-auto size-4 text-primary transition-transform group-hover:translate-x-0.5" />
      </div>
      <p className="mt-2 text-sm leading-6 text-muted-foreground">{description}</p>
    </>
  )

  const className = 'group block h-full rounded-lg border bg-card p-4 transition-colors hover:border-primary/50 focus-visible:outline-primary'
  return (
    <li className="min-w-0">
      {to.startsWith('#')
        ? <a href={to} className={className}>{content}</a>
        : <Link to={to} className={className}>{content}</Link>}
    </li>
  )
}

function SectionHeading({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string
  title: string
  description?: string
}) {
  return (
    <div className="mb-5">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-primary">{eyebrow}</p>
      <h2 className="mt-2 text-lg font-semibold tracking-tight">{title}</h2>
      {description && <p className="mt-1.5 max-w-3xl text-sm leading-6 text-muted-foreground">{description}</p>}
    </div>
  )
}

export function UsageGuidePage() {
  const currentUser = useAuthStore((state) => state.currentUser)
  const isAdmin = currentUser?.role === 'admin'
  const catalogNow = useNow()
  const {
    data: apiKeys = [],
    isLoading: apiKeysLoading,
    isFetching: apiKeysFetching,
    error: apiKeysError,
  } = useApiKeys()
  const usableApiKeys = useMemo(() => apiKeys.filter((key) => (
    key.status === 'active'
    && apiKeyExpiryState(key, catalogNow) !== 'expired'
    && (!key.ipRestricted || (key.allowedIps?.length ?? 0) > 0)
  )), [apiKeys, catalogNow])
  const [selectedCatalogKeyId, setSelectedCatalogKeyId] = useState('')
  const activeCatalogKeyId = usableApiKeys.some((key) => key.id === selectedCatalogKeyId)
    ? selectedCatalogKeyId
    : usableApiKeys[0]?.id ?? ''
  const catalogEnabled = Boolean(activeCatalogKeyId)
  const {
    data: providers = [],
    isLoading: providersLoading,
    isFetching: providersFetching,
    error: providersError,
  } = useProviders(
    activeCatalogKeyId,
    catalogEnabled,
  )
  const {
    data: aliases = [],
    isLoading: aliasesLoading,
    isFetching: aliasesFetching,
    error: aliasesError,
  } = useAliases(
    activeCatalogKeyId,
    catalogEnabled,
  )
  const { data: settings } = useSettings(isAdmin)
  const [selectedModel, setSelectedModel] = useState('')
  const gatewayOrigin = String(import.meta.env.VITE_API_BASE_URL || window.location.origin).replace(/\/+$/, '')

  const modelOptions = useMemo(() => {
    if (!activeCatalogKeyId || providersError || aliasesError || providersFetching || aliasesFetching || apiKeysFetching) return []
    return availableModelOptions(providers, aliases)
  }, [activeCatalogKeyId, aliases, aliasesError, aliasesFetching, apiKeysFetching, providers, providersError, providersFetching])
  const preferredModel = useMemo(
    () => preferredAvailableModel(modelOptions, settings?.gateway.defaultProvider),
    [modelOptions, settings?.gateway.defaultProvider],
  )

  const catalogLoading = providersLoading
    || providersFetching
    || aliasesLoading
    || aliasesFetching
    || apiKeysLoading || apiKeysFetching
  const catalogError = providersError || aliasesError || apiKeysError
  const activeModel = modelOptions.some((option) => option.id === selectedModel)
    ? selectedModel
    : preferredModel
  const setup = useClientSetup(activeCatalogKeyId, activeModel)
  const copyDisabled = catalogLoading || Boolean(catalogError) || setup.isFetching || Boolean(setup.error)
    || !setupAllowsCopy(setup.data, activeCatalogKeyId, activeModel)
  const clientProfiles = useMemo(() => buildClientProfiles({
    gatewayOrigin,
    selectedModel: activeModel || undefined,
  }), [activeModel, gatewayOrigin])

  return (
    <div className="w-full wrap-anywhere">
      <div className="pb-5">
        <PageHeader
          title="用户使用说明"
          description="从获取 API Key 到完成首次模型调用，并在请求日志中核对路由、Token、延迟和费用。"
        />
      </div>

      <section className="border-b pb-6">
        <div className="relative">
          <Badge variant="outline" className="absolute top-0 right-0">约 5 分钟</Badge>
          <SectionHeading
            eyebrow="Quick start"
            title="最短调用路径"
            description="普通用户只需要完成以下四步，不需要接触 Provider 凭证。"
          />
        </div>
        <ol className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <GuideStep index={1} title="获取 API Key" description="使用管理员签发的受限密钥。创建时请保存明文，之后无法再次查看。" to="/api-keys" />
          <GuideStep index={2} title="确认模型 ID" description={activeModel ? `当前选择 ${activeModel}。可用模型由密钥的访问权限决定。` : '选择 API Key，再从它的实时目录选择模型。'} to="/models" />
          <GuideStep index={3} title="选择客户端协议" description="Claude Code 使用 Anthropic Messages，Qwen Code 与 OpenAI SDK 使用 Chat Completions。" to="#client-setup" />
          <GuideStep index={4} title="核对请求日志" description="确认实际 Provider、模型、Token、计费和终止状态均符合预期。" to="/logs" />
        </ol>
      </section>

      <section id="client-setup" tabIndex={-1} className="scroll-mt-4 border-b py-6 outline-none">
        <SectionHeading
          eyebrow="Client setup"
          title="配置客户端"
          description="客户端使用 ModelPort 密钥。上游 Provider 凭证只保存在服务端。"
        />
        <div className="mb-5 rounded-xl border bg-card p-4 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <p className="text-sm font-semibold">选择当前可用模型</p>
              <p className="mt-1 text-xs leading-5 text-muted-foreground">
                服务端按密钥的模型、Provider 和项目策略筛选目录。请在实际客户端使用同一密钥请求 /v1/models，验证 IP 限制。
              </p>
            </div>
            <Badge variant="outline">{modelOptions.length} 个可用</Badge>
          </div>
          <div className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2">
            {usableApiKeys.length > 0 && (
              <div>
                <Label htmlFor="guide-api-key">用于查询目录的 API Key</Label>
                <Select
                  value={activeCatalogKeyId}
                  onValueChange={(value) => {
                    setSelectedCatalogKeyId(value)
                    setSelectedModel('')
                  }}
                  disabled={apiKeysLoading}
                >
                  <SelectTrigger id="guide-api-key" className="mt-1 w-full bg-background" aria-label="选择用于查询模型目录的 API 密钥">
                    <SelectValue placeholder="选择 API Key" />
                  </SelectTrigger>
                  <SelectContent>
                    {usableApiKeys.map((key) => (
                      <SelectItem key={key.id} value={key.id}>
                        {key.name}（{key.keyPreview || key.keyPrefix}）
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            )}
            {catalogError ? (
              <p className="mt-3 rounded-md border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700" role="alert">
                无法读取实时模型目录，请检查会话和后端状态后重试。为避免误导，下面不会填入固定模型。
              </p>
            ) : modelOptions.length > 0 ? (
              <div>
                <Label htmlFor="guide-model">可用模型</Label>
                <Select value={activeModel} onValueChange={setSelectedModel} disabled={catalogLoading}>
                  <SelectTrigger id="guide-model" className="mt-1 w-full bg-background" aria-label="选择可用模型">
                    <SelectValue placeholder={catalogLoading ? '正在加载模型目录…' : '选择模型'} />
                  </SelectTrigger>
                  <SelectContent>
                    {modelOptions.map((option) => (
                      <SelectItem key={option.id} value={option.id}>
                        {option.displayName}{option.kind === 'alias' ? '（逻辑模型）' : ''}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            ) : (
              <div className="col-span-full flex flex-wrap items-center justify-between gap-3 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
                <span>{catalogLoading ? '正在加载实时模型目录…' : usableApiKeys.length === 0 ? '当前没有可用于查询目录的有效 API Key。' : '所选密钥的模型、Provider 或项目策略未允许任何已启用模型。'}</span>
                {!catalogLoading && <Button asChild size="sm" variant="outline"><Link to={isAdmin ? '/models' : '/api-keys'}>{isAdmin ? '检查 Provider' : '创建或检查密钥'}</Link></Button>}
              </div>
            )}
          </div>
          <div className="mt-3"><ClientSetupStatus check={setup.data} pending={setup.isFetching} error={setup.error} hasSelection={Boolean(activeCatalogKeyId && activeModel)} isAdmin={isAdmin} onRetry={() => void setup.refetch()} /></div>
        </div>
        <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-2">
          {clientProfiles.map((profile) => (
            <article key={profile.id} className="min-w-0 rounded-xl border bg-card p-4 sm:p-5">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="flex items-center gap-2 font-semibold">
                  {profile.status === 'blocked' ? <AlertTriangle className="h-4 w-4 text-amber-600" /> : <Terminal className="h-4 w-4 text-primary" />}
                  {profile.name}
                </h3>
                <Badge variant="outline">{profile.status === 'supported' ? copyDisabled ? '待检查接入' : '配置检查通过' : '暂不支持'}</Badge>
              </div>
              <p className="mb-3 text-sm leading-6 text-muted-foreground">{profile.description}</p>
              {profile.status === 'supported' ? (
                <CodeBlock
                  protocol={profile.protocol === 'anthropic-messages' ? 'Anthropic Messages' : 'Chat Completions'}
                  copyLabel={`${profile.name} 配置`}
                  copyDisabled={copyDisabled}
                >
                  {profile.configuration}
                </CodeBlock>
              ) : (
                <div className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm leading-6 text-amber-950 dark:border-amber-900 dark:bg-amber-950/30 dark:text-amber-100">
                  <p>{profile.reason}</p>
                  <p className="mt-2 text-xs">{profile.followUp}</p>
                </div>
              )}
            </article>
          ))}
        </div>
      </section>

      <section className="grid gap-8 border-b py-8 lg:grid-cols-[1.35fr_0.65fr] lg:divide-x">
        <div className="lg:pr-8">
          <SectionHeading eyebrow="Verification" title="调用后检查" />
          <dl className="divide-y border-y">
            <div className="grid gap-1 py-4 sm:grid-cols-[160px_1fr] sm:gap-5">
              <dt className="font-medium">路由与模型</dt>
              <dd className="text-sm leading-6 text-muted-foreground">请求日志中的 Provider、请求模型和解析后模型应与预期一致。</dd>
            </div>
            <div className="grid gap-1 py-4 sm:grid-cols-[160px_1fr] sm:gap-5">
              <dt className="font-medium">用量与费用</dt>
              <dd className="text-sm leading-6 text-muted-foreground">优先使用上游返回的 Token，并核对本次请求保存的价格快照。</dd>
            </div>
            <div className="grid gap-1 py-4 sm:grid-cols-[160px_1fr] sm:gap-5">
              <dt className="font-medium">状态与延迟</dt>
              <dd className="text-sm leading-6 text-muted-foreground">区分上游错误、策略拒绝、超时和客户端主动取消，避免误判 Provider 故障。</dd>
            </div>
            <div className="grid gap-1 py-4 sm:grid-cols-[160px_1fr] sm:gap-5">
              <dt className="font-medium">权限边界</dt>
              <dd className="text-sm leading-6 text-muted-foreground">403 通常表示模型、Provider 或 IP 不在密钥策略内；429 表示配额或限流。</dd>
            </div>
          </dl>
        </div>

        <aside className="lg:pl-8">
          <SectionHeading eyebrow="Security" title="密钥安全" />
          <div className="space-y-4 text-sm leading-6 text-muted-foreground">
            <p>不要把 API Key 写入前端代码、聊天记录、截图或 Git 仓库。</p>
            <p>不同应用使用不同密钥，并限制允许的模型与 Provider；密钥泄露后立即吊销并重新签发。</p>
            <p>Dashboard 登录会话不能替代数据面 API Key，客户端调用必须携带独立密钥。</p>
          </div>
          <Button asChild variant="outline" className="mt-5">
            <Link to="/api-keys"><KeyRound className="h-4 w-4" />查看 API 密钥</Link>
          </Button>
        </aside>
      </section>

      {isAdmin && (
        <section className="border-b py-8">
          <SectionHeading
            eyebrow="Administrator"
            title="管理员：首次接入顺序"
            description="这部分只对管理员显示，完成后普通用户即可按上面的调用流程使用。"
          />
          <div className="divide-y border-y">
            <Link to="/models" className="group flex items-center gap-4 py-4">
              <Boxes className="h-5 w-5 shrink-0 text-primary" />
              <span className="min-w-0 flex-1"><span className="block font-medium">1. 接入模型与渠道</span><span className="mt-1 block text-sm text-muted-foreground">配置上游、凭证和默认路由</span></span>
              <ArrowRight className="h-4 w-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
            </Link>
            <Link to="/governance" className="group flex items-center gap-4 py-4">
              <Scale className="h-5 w-5 shrink-0 text-primary" />
              <span className="min-w-0 flex-1"><span className="block font-medium">2. 应用项目路由策略</span><span className="mt-1 block text-sm text-muted-foreground">在治理页明确本地与云外发边界；默认不会放行云 Provider</span></span>
              <ArrowRight className="h-4 w-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
            </Link>
            <Link to="/users" className="group flex items-center gap-4 py-4">
              <Users className="h-5 w-5 shrink-0 text-primary" />
              <span className="min-w-0 flex-1"><span className="block font-medium">3. 创建或确认用户</span><span className="mt-1 block text-sm text-muted-foreground">确认角色、状态和归属</span></span>
              <ArrowRight className="h-4 w-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
            </Link>
            <Link to="/api-keys" className="group flex items-center gap-4 py-4">
              <KeyRound className="h-5 w-5 shrink-0 text-primary" />
              <span className="min-w-0 flex-1"><span className="block font-medium">4. 签发最小权限密钥</span><span className="mt-1 block text-sm text-muted-foreground">限制模型、Provider 和预算</span></span>
              <ArrowRight className="h-4 w-4 text-muted-foreground transition-transform group-hover:translate-x-0.5" />
            </Link>
          </div>
        </section>
      )}

      <footer className="flex flex-wrap items-center justify-between gap-4 py-6 text-sm">
        <div className="flex items-center gap-2 text-muted-foreground">
          <ScrollText className="h-4 w-4 text-primary" />
          <span>完成调用后，请求日志是路由、用量和计费的最终核对入口。</span>
        </div>
        <Button asChild size="sm"><Link to="/logs">打开请求日志<ArrowRight className="h-4 w-4" /></Link></Button>
      </footer>
    </div>
  )
}
