import {useCallback, useEffect, useState} from 'react'
import {KeyRound, ArrowRight, RefreshCw, Plus} from 'lucide-react'
import {useAuth} from '@/contexts/AuthContext'
import {fetchAPI} from '@/lib/api/core'
import Link from './link'
import {useSearchParams} from './navigation'

const names = {ai:'AI 服务', market:'行情数据', ibkr:'IBKR', binance:'Binance', kraken:'Kraken'}
type Provider = keyof typeof names
type Config = {
    configured:boolean
    enabled:boolean
    endpoint?:string
    model?:string
    source?:string
    protocol?:string
    effort?:string
    profile_count?:number
    enabled_count?:number
}
type AIProfile = {
    id:string
    label:string
    configured:boolean
    enabled:boolean
    endpoint:string
    model:string
    protocol:string
    effort:string
}
type AIUsageInfo = {
    usage_reported:boolean
    input_tokens:number|null
    output_tokens:number|null
    reasoning_tokens:number|null
    cached_input_tokens:number|null
    total_tokens:number|null
    provider_cost_usd:number|null
    billing_basis:string
}
type CompareResult = {
    profile_id:string
    label:string
    model:string
    protocol:string
    effort:string
    ok:boolean
    message:string|null
    error:string|null
    duration_ms:number
    usage:AIUsageInfo
}
type AIUsageSummary = {
    window_days:number
    timezone:string
    generated_at:string
    summary:{
        total_calls:number
        success_calls:number
        failed_calls:number
        timeout_calls:number
        usage_reported_calls:number
        missing_usage_calls:number
        input_tokens:number
        output_tokens:number
        reasoning_tokens:number
        cached_input_tokens:number
        total_tokens:number
        reported_cost_usd:number|null
        cost_known_calls:number
        cost_unknown_calls:number
    }
    by_profile:{
        profile_id:string
        label:string
        protocol:string
        model:string
        calls:number
        success_calls:number
        failed_calls:number
        input_tokens:number
        output_tokens:number
        reasoning_tokens:number
        total_tokens:number
        avg_duration_ms:number
        reported_cost_usd:number|null
    }[]
    daily:{date:string, calls:number, failed_calls:number, total_tokens:number}[]
    recent:{
        created_at:string
        profile_id:string
        label:string
        protocol:string
        model:string
        effort:string
        mode:string
        outcome:string
        duration_ms:number
        usage_reported:boolean
        input_tokens:number|null
        output_tokens:number|null
        reasoning_tokens:number|null
        total_tokens:number|null
        provider_cost_usd:number|null
        error_kind:string|null
    }[]
}
type ServicesResponse = Record<Provider, Config> & {ai_profiles?: AIProfile[]}
type Backup = {scheduled:boolean, files:{time:number, bytes:number}[]}
type Status = {database:string, jobs:Record<string,number>, backup:Backup}

const panel = 'min-w-0 rounded-xl border border-line bg-panel p-4 sm:p-6'
const field = 'mt-1 block w-full min-w-0 rounded-md border border-line-strong bg-canvas px-3 py-2 text-base text-ink sm:text-sm'
const button = 'inline-flex items-center justify-center gap-2 rounded-md border border-line-strong px-3 py-2 text-sm font-medium hover:bg-panel-subtle disabled:opacity-50'
const primary = 'inline-flex items-center justify-center gap-2 rounded-md bg-ink px-4 py-2 text-sm font-medium text-canvas disabled:opacity-50'
const failure = (e:unknown) => e instanceof Error ? e.message : '请求失败，请重试'
const protocolLabel = (p?:string) => p === 'gemini' ? 'Gemini API' : p === 'responses' ? 'Responses API' : 'Chat Completions'
const fmtNum = (n:number|null|undefined) => n == null ? '—' : n.toLocaleString('zh-CN')
const fmtUsageLine = (u?:AIUsageInfo, ms?:number) => {
    const parts: string[] = []
    if (typeof ms === 'number') parts.push(`${(ms / 1000).toFixed(2)}s`)
    if (u?.usage_reported) {
        parts.push(`总 ${fmtNum(u.total_tokens)} tok`)
        if (u.input_tokens != null || u.output_tokens != null) {
            parts.push(`入 ${fmtNum(u.input_tokens)} / 出 ${fmtNum(u.output_tokens)}`)
        }
        if (u.reasoning_tokens) parts.push(`推理 ${fmtNum(u.reasoning_tokens)}`)
        if (u.provider_cost_usd != null) parts.push(`$${u.provider_cost_usd.toFixed(6)}`)
    } else if (u) {
        parts.push('上游未返回 Token 用量')
    }
    return parts.join(' · ')
}

export function ServiceLink() {
    const {user} = useAuth()
    if (user?.role !== 'admin') return null
    return <Link href="/admin/ops?tab=platform" className="mb-4 flex items-center gap-3 rounded-lg border border-line bg-panel p-4 hover:border-ink">
        <KeyRound className="h-5 w-5 shrink-0"/>
        <span className="flex-1"><strong>服务与 API Key</strong>
            <span className="block text-sm text-ink-muted">AI 多模型凭据、交叉评估、用量统计与券商设置</span></span>
        <ArrowRight className="h-4 w-4"/>
    </Link>
}

function AIOptions({protocol, effort, busy, onProtocolChange, onEffortChange}: {
    protocol: string
    effort: string
    busy: boolean
    onProtocolChange: (value: string) => void
    onEffortChange: (value: string) => void
}) {
    return <div className="grid gap-3 text-sm md:grid-cols-2">
        <label className="min-w-0">接口协议
            <select className={field} name="protocol" disabled={busy} value={protocol} onChange={e=>onProtocolChange(e.target.value)}>
                <option value="chat">Chat Completions</option>
                <option value="responses">Responses API</option>
                <option value="gemini">Gemini API (generateContent)</option>
            </select>
        </label>
        <label className="min-w-0">推理强度
            <select className={field} name="effort" disabled={busy} value={effort} onChange={e=>onEffortChange(e.target.value)}>
                <option value="default">模型默认</option>
                <option value="low">低 · low</option>
                <option value="medium">中 · medium</option>
                <option value="high">高 · high</option>
                <option value="xhigh">极高 · xhigh</option>
                <option value="max">最高 · max</option>
            </select>
        </label>
        <p className="text-xs leading-5 text-ink-muted md:col-span-2">仅对支持推理的模型指定强度（Gemini 极高/最高自动映射为 high）。强度越高，等待时间和费用可能越高。回答读取超时为 100 秒。</p>
    </div>
}

function nextAvailableId(base: string, existing: AIProfile[]) {
    const used = new Set(existing.map(p => p.id))
    if (!used.has(base)) return base
    for (let i = 2; i < 50; i++) {
        if (!used.has(`${base}-${i}`)) return `${base}-${i}`
    }
    return `${base}-${Date.now()}`
}

function AIProfileForm({existing, initial, onSaved, onCancel}: {
    existing: AIProfile[]
    initial?: AIProfile
    onSaved: (saved: AIProfile) => void
    onCancel?: () => void
}) {
    const {token} = useAuth()
    const [profileId, setProfileId] = useState(initial?.id || nextAvailableId('openai', existing))
    const [label, setLabel] = useState(initial?.label || 'GPT')
    const [protocol, setProtocol] = useState(initial?.protocol || 'responses')
    const [effort, setEffort] = useState(initial?.effort || 'default')
    const [endpoint, setEndpoint] = useState(initial?.endpoint || 'https://api.openai.com/v1')
    const [model, setModel] = useState(initial?.model || 'gpt-4o-mini')
    const [key, setKey] = useState('')
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')

    function applyPreset(kind: 'openai' | 'gemini' | 'vertex') {
        if (kind === 'vertex') {
            if (!initial) setProfileId(nextAvailableId('vertex', existing))
            setLabel('Vertex Gemini')
            setProtocol('gemini')
            setEndpoint('https://aiplatform.googleapis.com/v1/publishers/google')
            setModel('gemini-3.8-flash')
        } else if (kind === 'gemini') {
            if (!initial) setProfileId(nextAvailableId('gemini', existing))
            setLabel('Gemini')
            setProtocol('gemini')
            setEndpoint('https://generativelanguage.googleapis.com/v1beta')
            setModel('gemini-3.8-flash')
        } else {
            if (!initial) setProfileId(nextAvailableId('openai', existing))
            setLabel('GPT')
            setProtocol('responses')
            setEndpoint('https://api.openai.com/v1')
            setModel('gpt-4o-mini')
        }
    }

    function handleProtocolChange(nextProtocol: string) {
        setProtocol(nextProtocol)
        if (nextProtocol === 'gemini') {
            if (!endpoint || endpoint === 'https://api.openai.com/v1') setEndpoint('https://generativelanguage.googleapis.com/v1beta')
            if (!model || model === 'gpt-4o-mini') setModel('gemini-3.8-flash')
        } else {
            if (endpoint === 'https://generativelanguage.googleapis.com/v1beta' || endpoint === 'https://aiplatform.googleapis.com/v1/publishers/google') setEndpoint('https://api.openai.com/v1')
            if (model === 'gemini-3.8-flash' || model === 'gemini-2.5-flash') setModel('gpt-4o-mini')
        }
    }

    async function submit(event: React.FormEvent) {
        event.preventDefault()
        if (!token || busy) return
        setBusy(true); setError('')
        try {
            const targetId = (initial?.id || profileId).trim().toLowerCase()
            const saved = await fetchAPI<AIProfile>(
                `/api/personal/ai/profiles/${encodeURIComponent(targetId)}`,
                {method:'PUT', body: JSON.stringify({label, key, endpoint, model, protocol, effort})},
                token,
            )
            onSaved(saved)
        } catch (e) { setError(failure(e)) }
        finally { setBusy(false) }
    }

    return <form autoComplete="off" className="space-y-4 rounded-lg border border-line bg-canvas/40 p-4 text-sm" onSubmit={submit}>
        {!initial && <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs text-ink-muted">快捷预设：</span>
            <button type="button" className={button} disabled={busy} onClick={()=>applyPreset('openai')}>OpenAI / GPT</button>
            <button type="button" className={button} disabled={busy} onClick={()=>applyPreset('gemini')}>AI Studio (AIza)</button>
            <button type="button" className={button} disabled={busy} onClick={()=>applyPreset('vertex')}>Vertex AI (AQ.)</button>
        </div>}
        <div className="grid gap-3 md:grid-cols-2">
            <label className="min-w-0">配置标识
                <input name="profile_id" required disabled={busy || Boolean(initial)} className={field + ' font-mono'}
                    value={profileId} onChange={e=>setProfileId(e.target.value)} placeholder="openai / gemini"/>
            </label>
            <label className="min-w-0">显示名称
                <input name="label" required maxLength={40} disabled={busy} className={field}
                    value={label} onChange={e=>setLabel(e.target.value)} placeholder="如 GPT 评审 / Gemini"/>
            </label>
        </div>
        <label className="block">API 地址
            <input name="endpoint" type="url" required disabled={busy} className={field}
                value={endpoint} onChange={e=>setEndpoint(e.target.value)}/>
        </label>
        <label className="block">模型
            <input name="model" required disabled={busy} className={field}
                value={model} onChange={e=>setModel(e.target.value)}/>
        </label>
        <AIOptions protocol={protocol} effort={effort} busy={busy} onProtocolChange={handleProtocolChange} onEffortChange={setEffort}/>
        <label className="block">API Key
            <input type="password" autoComplete="new-password" name="key" required disabled={busy} className={field}
                value={key} onChange={e=>setKey(e.target.value)} placeholder="加密保存后不再显示"/>
        </label>
        <div className="flex flex-wrap gap-2">
            <button className={primary} disabled={busy}>{busy ? '保存中…' : '加密保存'}</button>
            {onCancel && <button type="button" className={button} disabled={busy} onClick={onCancel}>取消</button>}
        </div>
        {error && <p role="status" className="rounded-lg bg-panel-subtle p-3 text-xs text-loss">{error}</p>}
    </form>
}

function AIProfileCard({profile, onUpdated, onRemoved, onUsageChanged}: {
    profile: AIProfile
    onUpdated: (profile: AIProfile) => void
    onRemoved: (id: string) => void
    onUsageChanged: () => void
}) {
    const {token} = useAuth()
    const [busy, setBusy] = useState(false)
    const [editing, setEditing] = useState(false)
    const [models, setModels] = useState<string[]>([])
    const [message, setMessage] = useState('')
    const [usageNote, setUsageNote] = useState('')
    const [error, setError] = useState('')

    async function patch(changes: Record<string, unknown>) {
        if (!token || busy) return
        setBusy(true); setMessage(''); setUsageNote(''); setError('')
        try {
            const updated = await fetchAPI<AIProfile>(
                `/api/personal/ai/profiles/${encodeURIComponent(profile.id)}`,
                {method:'PATCH', body: JSON.stringify(changes)},
                token,
            )
            onUpdated(updated)
            setMessage('设置已更新。')
        } catch (e) { setError(failure(e)) }
        finally { setBusy(false) }
    }

    async function remove() {
        if (!token || busy || !confirm(`确认删除 AI 配置「${profile.label}」的凭据？`)) return
        setBusy(true); setMessage(''); setError('')
        try {
            await fetchAPI(`/api/personal/ai/profiles/${encodeURIComponent(profile.id)}`, {method:'DELETE'}, token)
            onRemoved(profile.id)
        } catch (e) { setError(failure(e)); setBusy(false) }
    }

    async function action(kind: 'test' | 'run', text = '') {
        if (!token || busy) return
        setBusy(true); setMessage(''); setUsageNote(''); setError('')
        try {
            const result = await fetchAPI<{message:string, models?:string[], usage?:AIUsageInfo, duration_ms?:number}>(
                `/api/personal/ai/profiles/${encodeURIComponent(profile.id)}/${kind}`,
                {method:'POST', body: JSON.stringify(kind === 'run' ? {text} : {})},
                token,
            )
            setMessage(result.message)
            if (result.models) setModels(result.models)
            if (kind === 'run') {
                setUsageNote(fmtUsageLine(result.usage, result.duration_ms))
                onUsageChanged()
            }
        } catch (e) {
            setError(failure(e))
            if (kind === 'run') onUsageChanged()
        } finally { setBusy(false) }
    }

    if (editing) {
        return <AIProfileForm existing={[profile]} initial={profile} onSaved={saved=>{
            onUpdated(saved)
            setEditing(false)
            setModels([])
            setMessage('已加密保存，服务默认关闭。')
        }} onCancel={()=>setEditing(false)}/>
    }

    return <div className="space-y-4 rounded-lg border border-line bg-canvas/30 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-base font-semibold text-ink">{profile.label}</h3>
                    <span className="rounded bg-panel-subtle px-2 py-0.5 font-mono text-xs text-ink-muted">{profile.id}</span>
                    <span className="rounded bg-panel-subtle px-2 py-0.5 text-xs text-ink-muted">{protocolLabel(profile.protocol)}</span>
                </div>
                <p className="mt-1 break-all text-xs text-ink-muted">{profile.endpoint} · {profile.model} · 凭据已加密</p>
            </div>
            <button type="button" role="switch" aria-label={`启用 ${profile.label}`} aria-checked={profile.enabled} disabled={busy}
                className="flex shrink-0 items-center gap-2 text-sm" onClick={()=>patch({enabled:!profile.enabled})}>
                {profile.enabled ? '已启用' : '已关闭'}
                <span className={'w-10 rounded-full p-1 '+(profile.enabled?'bg-ink':'bg-line-strong')}>
                    <span className={'block h-4 w-4 rounded-full bg-canvas transition-transform '+(profile.enabled?'translate-x-4':'')}/>
                </span>
            </button>
        </div>

        <div className="flex flex-wrap gap-2">
            <button type="button" className={primary} disabled={busy} onClick={()=>action('test')}>测试连接</button>
            <button type="button" className={button} disabled={busy} onClick={()=>{setEditing(true);setMessage('');setError('')}}>更新配置</button>
            <button type="button" className={button} disabled={busy} onClick={remove}>删除凭据</button>
        </div>

        <AIOptions
            protocol={profile.protocol}
            effort={profile.effort}
            busy={busy}
            onProtocolChange={value=>patch({protocol:value})}
            onEffortChange={value=>patch({effort:value})}
        />

        {models.length > 0 && <label className="block text-sm">可用模型
            <select className={field} disabled={busy} value={profile.model} onChange={e=>patch({model:e.target.value})}>
                {!models.includes(profile.model) && <option value={profile.model}>请选择模型</option>}
                {models.map(m=><option key={m}>{m}</option>)}
            </select>
        </label>}

        {profile.enabled && <form className="space-y-3 border-t border-line pt-3" onSubmit={event=>{
            event.preventDefault()
            action('run', String(new FormData(event.currentTarget).get('text') || ''))
        }}>
            <label className="block text-sm">单独提问（{profile.label}）
                <textarea name="text" className={field} rows={2} required maxLength={3000} placeholder="输入要发送给该模型的内容"/>
            </label>
            <button className={primary} disabled={busy}>发送给 {profile.label}</button>
        </form>}

        {(busy || message || error) && <div role="status" className="space-y-1 rounded-lg bg-panel-subtle p-3 text-sm">
            <p className="whitespace-pre-wrap break-words [overflow-wrap:anywhere]">{busy ? '处理中…' : error || message}</p>
            {usageNote && !busy && <p className="tn-nums text-xs text-ink-muted">{usageNote}</p>}
        </div>}
    </div>
}

function AIComparePanel({profiles, onUsageChanged}: {profiles: AIProfile[], onUsageChanged: () => void}) {
    const {token} = useAuth()
    const enabled = profiles.filter(p => p.enabled)
    const [selected, setSelected] = useState<string[]>(() => enabled.map(p => p.id))
    const [text, setText] = useState('')
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')
    const [results, setResults] = useState<CompareResult[]>([])

    const activeIds = enabled.map(p => p.id)
    const effectiveSelected = selected.filter(id => activeIds.includes(id))
    const chosen = effectiveSelected.length >= 2 ? effectiveSelected : activeIds.slice(0, Math.min(activeIds.length, 5))

    if (enabled.length < 2) return null

    function toggle(id: string) {
        const next = chosen.includes(id) ? chosen.filter(x => x !== id) : [...chosen, id]
        setSelected(next)
    }

    async function submit(event: React.FormEvent) {
        event.preventDefault()
        if (!token || busy || chosen.length < 2) return
        setBusy(true); setError(''); setResults([])
        try {
            const res = await fetchAPI<{results: CompareResult[]}>(
                '/api/personal/ai/compare',
                {method:'POST', body: JSON.stringify({profile_ids: chosen, text})},
                token,
            )
            setResults(res.results)
            onUsageChanged()
        } catch (e) { setError(failure(e)) }
        finally { setBusy(false) }
    }

    return <section className={panel + ' space-y-4'}>
        <div>
            <h2 className="text-lg font-semibold">多模型交叉评估</h2>
            <p className="mt-1 text-sm text-ink-muted">将同一问题并发发送给多个已启用的模型，独立输出结论并记录各自真实 Token 用量。</p>
        </div>
        <div className="flex flex-wrap gap-2">
            {enabled.map(p => {
                const checked = chosen.includes(p.id)
                return <label key={p.id} className={'inline-flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium '+(checked?'border-ink bg-ink text-canvas':'border-line bg-canvas text-ink-muted')}>
                    <input type="checkbox" className="sr-only" checked={checked} onChange={()=>toggle(p.id)}/>
                    <span>{p.label}</span>
                    <span className="opacity-75">{p.model}</span>
                </label>
            })}
        </div>
        <form className="space-y-3" onSubmit={submit}>
            <label className="block text-sm">评估问题
                <textarea className={field} rows={3} required maxLength={3000} value={text} onChange={e=>setText(e.target.value)}
                    placeholder="例如：把同一段盘前判断与实际操作发给 GPT 和 Gemini 交叉评审"/>
            </label>
            <button className={primary} disabled={busy || chosen.length < 2}>
                {busy ? '并发评估中…' : `并发交叉评估（${chosen.length} 个模型）`}
            </button>
        </form>
        {error && <p role="status" className="rounded-lg bg-panel-subtle p-3 text-sm text-loss">{error}</p>}
        {results.length > 0 && <div className="grid gap-3 md:grid-cols-2">
            {results.map(item => <div key={item.profile_id} className="min-w-0 space-y-2 rounded-lg border border-line bg-canvas/40 p-3.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="min-w-0">
                        <strong className="text-sm text-ink">{item.label}</strong>
                        <span className="ml-2 text-xs text-ink-muted">{item.model}</span>
                    </div>
                    <span className={'rounded px-2 py-0.5 text-xs '+(item.ok?'bg-profit/10 text-profit':'bg-loss/10 text-loss')}>
                        {item.ok ? '完成' : '失败'}
                    </span>
                </div>
                <p className="tn-nums text-xs text-ink-muted">{fmtUsageLine(item.usage, item.duration_ms)}</p>
                <p className="whitespace-pre-wrap break-words text-sm leading-6 text-ink [overflow-wrap:anywhere]">
                    {item.ok ? item.message : item.error}
                </p>
            </div>)}
        </div>}
    </section>
}

function AIUsagePanel({usage, days, busy, onDaysChange, onRefresh}: {
    usage: AIUsageSummary | null
    days: number
    busy: boolean
    onDaysChange: (days: number) => void
    onRefresh: () => void
}) {
    const s = usage?.summary
    return <section className={panel + ' space-y-4'}>
        <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
                <h2 className="text-lg font-semibold">AI 用量统计</h2>
                <p className="mt-1 text-xs text-ink-muted">仅记录模型、Token、耗时与失败状态，不保存提问正文或密钥；费用仅统计上游明确返回项，不把估算当账单。</p>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
                {[7, 30, 90].map(d => <button key={d} type="button" disabled={busy}
                    onClick={()=>onDaysChange(d)}
                    className={'rounded-full border px-2.5 py-1 text-xs font-medium '+(days===d?'border-ink bg-ink text-canvas':'border-line bg-canvas text-ink-muted')}>
                    近 {d} 天
                </button>)}
                <button type="button" className={button} disabled={busy} onClick={onRefresh} aria-label="刷新 AI 用量">
                    <RefreshCw size={14}/>
                </button>
            </div>
        </div>

        {s && <>
            <div className="grid gap-3 sm:grid-cols-3">
                <div className="rounded-lg border border-line bg-canvas/40 p-3">
                    <p className="text-xs text-ink-muted">总调用次数</p>
                    <p className="tn-nums mt-1 text-xl font-semibold text-ink">{fmtNum(s.total_calls)}</p>
                    <p className="tn-nums mt-1 text-xs text-ink-muted">成功 {s.success_calls} · 失败 {s.failed_calls}{s.timeout_calls ? `（超时 ${s.timeout_calls}）` : ''}</p>
                </div>
                <div className="rounded-lg border border-line bg-canvas/40 p-3">
                    <p className="text-xs text-ink-muted">累计 Token</p>
                    <p className="tn-nums mt-1 text-xl font-semibold text-ink">{fmtNum(s.total_tokens)}</p>
                    <p className="tn-nums mt-1 text-xs text-ink-muted">入 {fmtNum(s.input_tokens)} · 出 {fmtNum(s.output_tokens)}{s.reasoning_tokens ? ` · 推理 ${fmtNum(s.reasoning_tokens)}` : ''}</p>
                </div>
                <div className="rounded-lg border border-line bg-canvas/40 p-3">
                    <p className="text-xs text-ink-muted">账单费用口径</p>
                    <p className="tn-nums mt-1 text-xl font-semibold text-ink">
                        {s.reported_cost_usd != null ? `$${s.reported_cost_usd.toFixed(4)}` : '费用未知'}
                    </p>
                    <p className="tn-nums mt-1 text-xs text-ink-muted">
                        {s.reported_cost_usd != null
                            ? `已报费用 ${s.cost_known_calls} 次 · 未知 ${s.cost_unknown_calls} 次`
                            : `仅统计 Token（${s.usage_reported_calls} 次上报 / ${s.missing_usage_calls} 次缺失）`}
                    </p>
                </div>
            </div>

            {usage.by_profile.length > 0 && <div className="-mx-1 overflow-x-auto rounded-md border border-line bg-canvas/30">
                <table className="w-full min-w-[480px] border-collapse text-xs">
                    <thead>
                        <tr className="border-b border-line bg-panel-subtle/70 text-left text-ink-muted">
                            <th className="px-3 py-2 font-semibold">配置 / 模型</th>
                            <th className="px-3 py-2 text-right font-semibold">调用</th>
                            <th className="px-3 py-2 text-right font-semibold">输入</th>
                            <th className="px-3 py-2 text-right font-semibold">输出</th>
                            <th className="px-3 py-2 text-right font-semibold">推理</th>
                            <th className="px-3 py-2 text-right font-semibold">总计</th>
                            <th className="px-3 py-2 text-right font-semibold">均耗时</th>
                        </tr>
                    </thead>
                    <tbody className="divide-y divide-line tn-nums">
                        {usage.by_profile.map(row => <tr key={`${row.profile_id}-${row.protocol}-${row.model}`}>
                            <td className="px-3 py-2">
                                <span className="font-medium text-ink">{row.label}</span>
                                <span className="ml-1.5 text-ink-muted">{row.model}</span>
                            </td>
                            <td className="px-3 py-2 text-right">{row.calls}{row.failed_calls ? ` (${row.failed_calls}败)` : ''}</td>
                            <td className="px-3 py-2 text-right">{fmtNum(row.input_tokens)}</td>
                            <td className="px-3 py-2 text-right">{fmtNum(row.output_tokens)}</td>
                            <td className="px-3 py-2 text-right">{fmtNum(row.reasoning_tokens)}</td>
                            <td className="px-3 py-2 text-right font-medium text-ink">{fmtNum(row.total_tokens)}</td>
                            <td className="px-3 py-2 text-right">{(row.avg_duration_ms / 1000).toFixed(2)}s</td>
                        </tr>)}
                    </tbody>
                </table>
            </div>}

            {usage.recent.length > 0 && <div className="space-y-1.5">
                <p className="text-xs font-semibold text-ink-muted">最近调用记录</p>
                <div className="divide-y divide-line rounded-md border border-line bg-canvas/30">
                    {usage.recent.slice(0, 10).map((item, idx) => <div key={`${item.created_at}-${idx}`} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs">
                        <div className="flex flex-wrap items-center gap-2">
                            <span className="tn-nums text-ink-muted">{new Date(item.created_at).toLocaleString('zh-CN', {timeZone:'Asia/Shanghai', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hour12:false})}</span>
                            <span className="font-medium text-ink">{item.label}</span>
                            <span className="text-ink-muted">{item.model}</span>
                            <span className="rounded bg-panel-subtle px-1.5 py-0.5 text-[11px] text-ink-muted">{item.mode === 'compare' ? '交叉' : '单次'}</span>
                        </div>
                        <div className="flex items-center gap-2 tn-nums">
                            <span className={item.outcome === 'SUCCESS' ? 'text-profit' : 'text-loss'}>
                                {item.outcome === 'SUCCESS' ? '成功' : item.outcome === 'TIMEOUT' ? '超时' : '失败'}
                            </span>
                            <span className="text-ink-muted">{item.usage_reported ? `${fmtNum(item.total_tokens)} tok` : '—'}</span>
                            <span className="text-ink-muted">{(item.duration_ms / 1000).toFixed(2)}s</span>
                        </div>
                    </div>)}
                </div>
            </div>}

            {s.total_calls === 0 && <p className="text-xs text-ink-muted">近 {days} 天暂无 AI 调用记录。</p>}
        </>}
    </section>
}

function AIWorkspace({profiles, onProfilesChange}: {
    profiles: AIProfile[]
    onProfilesChange: (next: AIProfile[]) => void
}) {
    const {token} = useAuth()
    const [adding, setAdding] = useState(profiles.length === 0)
    const [days, setDays] = useState(30)
    const [usage, setUsage] = useState<AIUsageSummary | null>(null)
    const [usageBusy, setUsageBusy] = useState(false)

    const loadUsage = useCallback(async (windowDays = days) => {
        if (!token) return
        setUsageBusy(true)
        try {
            const data = await fetchAPI<AIUsageSummary>(`/api/personal/ai/usage?days=${windowDays}`, {}, token)
            setUsage(data)
        } catch {
            // Keep existing usage snapshot if refresh fails.
        } finally {
            setUsageBusy(false)
        }
    }, [days, token])

    useEffect(() => { void loadUsage(days) }, [days, loadUsage])

    function handleSaved(saved: AIProfile) {
        const exists = profiles.some(p => p.id === saved.id)
        const next = exists ? profiles.map(p => p.id === saved.id ? saved : p) : [...profiles, saved]
        onProfilesChange(next)
        setAdding(false)
    }

    function handleRemoved(id: string) {
        const next = profiles.filter(p => p.id !== id)
        onProfilesChange(next)
        if (next.length === 0) setAdding(true)
    }

    return <div className="min-w-0 space-y-5">
        <section className={panel + ' space-y-4'}>
            <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                    <h2 className="text-lg font-semibold">AI 服务（多模型配置）</h2>
                    <p className="mt-1 text-sm text-ink-muted">
                        可同时保存 GPT（Chat / Responses）与 Gemini 原生接口，各配置独立加密与开关，支持并发交叉评估。
                    </p>
                </div>
                {!adding && <button type="button" className={button} onClick={()=>setAdding(true)}>
                    <Plus size={15}/>新增配置
                </button>}
            </div>

            {adding && <AIProfileForm
                existing={profiles}
                onSaved={handleSaved}
                onCancel={profiles.length > 0 ? ()=>setAdding(false) : undefined}
            />}

            {profiles.length > 0 && <div className="space-y-3">
                {profiles.map(p => <AIProfileCard
                    key={p.id}
                    profile={p}
                    onUpdated={handleSaved}
                    onRemoved={handleRemoved}
                    onUsageChanged={()=>void loadUsage(days)}
                />)}
            </div>}
        </section>

        <AIComparePanel profiles={profiles} onUsageChanged={()=>void loadUsage(days)}/>
        <AIUsagePanel
            usage={usage}
            days={days}
            busy={usageBusy}
            onDaysChange={d => setDays(d)}
            onRefresh={()=>void loadUsage(days)}
        />
    </div>
}

function Editor({id, config, update}: {id:Exclude<Provider, 'ai'>, config:Config, update:(value:Config)=>void}) {
    const {token} = useAuth()
    const [busy, setBusy] = useState(false)
    const [message, setMessage] = useState('')
    const [error, setError] = useState('')
    const [editing, setEditing] = useState(!config.configured)
    const broker = id !== 'market'
    async function send(method:string, body?:object, action='') {
        if (!token || busy) return
        setBusy(true); setMessage(''); setError('')
        try {
            const result = await fetchAPI('/api/personal/services/'+id+action,
                {method,body:body ? JSON.stringify(body) : undefined}, token)
            if (action) {
                setMessage(result.message)
            } else {
                update(result)
                setEditing(!result.configured)
                setMessage(method === 'PUT' ? '已加密保存，服务默认关闭。' : method === 'DELETE' ? '凭据已移除。' : '设置已更新。')
            }
        } catch (e) { setError(failure(e)) }
        finally { setBusy(false) }
    }
    return <section className={panel}>
        <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-lg font-semibold">{names[id]}</h2>
            {config.configured && <button type="button" role="switch" aria-checked={config.enabled} disabled={busy || editing}
                className="flex items-center gap-2 text-sm" onClick={()=>send('PATCH',{enabled:!config.enabled})}>
                {config.enabled ? '已启用' : '已关闭'}
                <span className={'w-10 rounded-full p-1 '+(config.enabled?'bg-ink':'bg-line-strong')}>
                    <span className={'block h-4 w-4 rounded-full bg-canvas transition-transform '+(config.enabled?'translate-x-4':'')}/>
                </span>
            </button>}
        </div>
        <p className="mt-2 text-sm leading-6 text-ink-muted">
            {broker ? '仅管理凭据。请使用只读权限，关闭交易和提现。启用仅允许使用这组凭据，不会自动同步或下单。'
            : '连接测试会查询 AAPL 报价，可能消耗数据额度。'}
        </p>
        {editing ? <form autoComplete="off" className="mt-5 space-y-4 text-sm" onSubmit={event=>{
            event.preventDefault()
            send('PUT',Object.fromEntries(new FormData(event.currentTarget)))
        }}>
            {id==='market' && <label className="block">行情源<select name="source" className={field} defaultValue={config.source || 'finnhub'}>
                <option value="finnhub">Finnhub</option><option value="twelve">Twelve Data</option>
            </select></label>}
            <label className="block">{id==='ibkr'?'Flex Token':'API Key'}
                <input type="password" autoComplete="new-password" name="key" required className={field} placeholder="加密保存后不再显示"/></label>
            {broker && <label className="block">{id==='ibkr'?'Flex Query ID':'API Secret'}
                <input type="password" autoComplete="new-password" name="secret" required className={field}/></label>}
            <div className="flex flex-wrap gap-2">
                <button className={primary} disabled={busy}>加密保存</button>
                {config.configured && <button type="button" className={button} disabled={busy} onClick={()=>setEditing(false)}>取消</button>}
            </div>
        </form> : <>
            <p className="my-4 break-all text-sm">{config.source} · 凭据已加密</p>
            <div className="flex flex-wrap gap-2">
                {!broker && <button className={primary} disabled={busy} onClick={()=>send('POST',{},'/test')}>测试连接</button>}
                <button className={button} disabled={busy} onClick={()=>{setEditing(true);setMessage('');setError('')}}>更新配置</button>
                <button className={button} disabled={busy} onClick={()=>{if(confirm('确认删除 '+names[id]+' 的凭据并关闭服务？')) send('DELETE')}}>删除凭据</button>
            </div>
            {config.enabled && !broker && <form className="mt-5 space-y-3 border-t border-line pt-4" onSubmit={event=>{
                event.preventDefault()
                send('POST',{text:new FormData(event.currentTarget).get('text')},'/run')
            }}>
                <label className="block text-sm">证券代码
                    <textarea name="text" className={field} rows={1} required maxLength={20} placeholder="AAPL"/></label>
                <button className={primary} disabled={busy}>查询报价</button>
            </form>}
        </>}
        {(busy||message||error) && <p role="status" className="mt-4 whitespace-pre-wrap break-words rounded-lg bg-panel-subtle p-3 text-sm [overflow-wrap:anywhere]">{busy?'处理中…':error||message}</p>}
    </section>
}

export function PersonalOps() {
    const {user,token} = useAuth()
    const tab = useSearchParams().get('tab')
    const [configs,setConfigs] = useState<Record<Provider,Config>>()
    const [aiProfiles,setAiProfiles] = useState<AIProfile[]>([])
    const [id,setId] = useState<Provider>('ai')
    const [status,setStatus] = useState<Status>()
    const [error,setError] = useState('')
    const [busy,setBusy] = useState(false)
    const admin = user?.role==='admin'
    async function load(backup=false) {
        if (!token || !admin) return
        setError(''); setBusy(true)
        try {
            if (backup) await fetchAPI('/api/personal/backup',{method:'POST'},token)
            setStatus(await fetchAPI('/api/personal/status',{},token))
        } catch(e) {setError(failure(e))}
        finally {setBusy(false)}
    }
    useEffect(()=>{
        if (token && admin) {
            fetchAPI<ServicesResponse>('/api/personal/services',{},token).then(data => {
                setConfigs(data)
                setAiProfiles(data.ai_profiles || [])
            }).catch(e=>setError(failure(e)))
        }
    },[token,admin])
    useEffect(()=>{ if (tab!=='platform') void load() },[tab,token,admin])
    if(!admin) return <p>仅限日志所有者访问</p>

    function updateProfiles(next: AIProfile[]) {
        setAiProfiles(next)
        if (!configs) return
        const enabledCount = next.filter(p => p.enabled).length
        setConfigs({
            ...configs,
            ai: {
                ...configs.ai,
                configured: next.length > 0,
                enabled: enabledCount > 0,
                profile_count: next.length,
                enabled_count: enabledCount,
            },
        })
    }

    function statusTag(p: Provider) {
        if (!configs) return '未配置'
        if (p === 'ai') {
            if (aiProfiles.length === 0) return '未配置'
            const enabledCount = aiProfiles.filter(item => item.enabled).length
            return enabledCount > 0 ? `${enabledCount}/${aiProfiles.length} 启用` : `${aiProfiles.length} 已关闭`
        }
        return configs[p].enabled ? '已启用' : configs[p].configured ? '已关闭' : '未配置'
    }

    return <div className="mx-auto max-w-4xl space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-3">
            <h1 className="text-2xl font-bold">系统管理</h1>
            <Link href="/settings" className={button}>返回设置</Link>
        </div>
        <nav className="flex gap-4 border-b border-line text-sm">
            {['platform','backup'].map(t=><Link key={t} href={'/admin/ops?tab='+t}
                className={'pb-3 '+((tab==='platform')===(t==='platform')?'border-b-2 border-ink font-semibold':'text-ink-muted')}>
                {t==='platform'?'服务与 API Key':'运行状态与备份'}</Link>)}
            <Link href="/admin/jobs">后台任务</Link>
        </nav>
        {error && <p role="alert" className={panel}>{error}</p>}
        {tab==='platform' ? configs && <div className="grid items-start gap-4 sm:grid-cols-[200px_minmax(0,1fr)]">
            <div className="grid grid-cols-2 gap-1 sm:grid-cols-1">
                {(Object.keys(names) as Provider[]).map(p=><button key={p} onClick={()=>setId(p)} aria-pressed={p===id}
                    className={'flex items-center justify-between gap-1 rounded-lg px-3 py-3 text-left text-sm '+(id===p?'bg-ink text-canvas':'hover:bg-panel')}>
                    {names[p]}<span className="text-xs opacity-80">{statusTag(p)}</span></button>)}
            </div>
            {id === 'ai'
                ? <AIWorkspace profiles={aiProfiles} onProfilesChange={updateProfiles}/>
                : <Editor key={id} id={id} config={configs[id]} update={value=>setConfigs({...configs,[id]:value})}/>}
        </div> : <>
            <section className={panel}>
                <div className="flex items-center justify-between gap-2"><h2 className="font-semibold">运行状态</h2>
                    <button disabled={busy} className={button} onClick={()=>load()}><RefreshCw size={14}/>刷新</button></div>
                {status && <p className="mt-3 text-sm leading-6">API 正常 · {status.database} 已连接 · 排队 {status.jobs.QUEUED||0} · 运行中 {status.jobs.RUNNING||0} · 失败 {status.jobs.FAILED||0}</p>}
            </section>
            <section className={panel}>
                <div className="flex items-center justify-between gap-2"><h2 className="font-semibold">加密备份</h2>
                    <button className={primary} disabled={busy} onClick={()=>load(true)}>{busy?'处理中…':'立即备份'}</button></div>
                {status && <><p className="my-3 text-sm text-ink-muted">{status.backup.scheduled?'每天 03:20（北京时间）':'自动备份未运行'} · VPS 保留 14 天 · 最近 14 份</p>
                {status.backup.files.map(f=><div key={f.time} className="flex justify-between gap-2 border-t border-line py-3 text-sm tn-nums">
                    <span>{new Date(f.time*1000).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'})}</span><span>{Math.ceil(f.bytes/1024)} KB</span></div>)}</>}
            </section>
        </>}
    </div>
}
