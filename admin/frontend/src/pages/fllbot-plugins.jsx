import { useCallback, useEffect, useRef, useState } from 'react'
import { BookOpen, Cable, Check, ChevronDown, Copy, ExternalLink, Puzzle, RefreshCw, X } from 'lucide-react'
import { StatusPill } from '../components.jsx'
import { copyText } from '../lib/api.js'
import { fllbotApi } from '../lib/fllbot.js'
import { renderMarkdown } from '../lib/markdown.js'

/**
 * FLLBot 插件页：只负责「发现」。
 *
 * 插件来自运行中的 FLLBot 实例（/api/plugins），与 NoneBot / AstrBot 的
 * 「已发现插件」列表一致；连接信息由「服务 → FLLBot」目录自动读取，
 * 启用、停用、配置项与 LLM 设置都由 FLLBot 自己的 WebUI 负责，
 * 这里不再提供任何写入入口。
 */
export function FllbotPluginPanel({ onCountChange, onOpenWebUi, onOpenService }) {
  const [connection, setConnection] = useState(null)
  const [status, setStatus] = useState({ online: false, loading: true, version: '', connections: 0, error: '' })
  const [plugins, setPlugins] = useState([])
  const [expanded, setExpanded] = useState('')
  const [busy, setBusy] = useState('')
  const [readme, setReadme] = useState(null)
  const [readmeCopied, setReadmeCopied] = useState(false)
  const readmeBodyRef = useRef(null)

  const openReadme = async (plugin) => {
    setReadmeCopied(false)
    setReadme({ plugin, content: '', error: '', loading: true })
    try {
      const data = await fllbotApi.pluginReadme(plugin.name)
      setReadme({ plugin, content: String(data?.content || ''), error: '', loading: false })
    } catch (reason) {
      setReadme({ plugin, content: '', error: reason.message || '读取插件说明失败', loading: false })
    }
  }

  // 复制全文取渲染后的可见文本（表格按列、代码块保留换行），贴到聊天窗口即可直接用。
  const copyReadme = async () => {
    const text = readmeBodyRef.current?.innerText?.trim()
    if (!text) return
    const copied = await copyText(text)
    if (!copied) return
    setReadmeCopied(true)
    window.setTimeout(() => setReadmeCopied(false), 1800)
  }

  const refresh = useCallback(async () => {
    setBusy('refresh')
    setStatus((prev) => ({ ...prev, loading: true, error: '' }))
    try {
      const data = await fllbotApi.status()
      const online = Boolean(data?.online)
      setStatus({
        online,
        loading: false,
        version: data?.version || '',
        connections: Number(data?.connections || 0),
        error: online ? '' : String(data?.error || ''),
      })
      if (!online) {
        setPlugins([])
        return
      }
      const list = await fllbotApi.plugins().catch(() => [])
      setPlugins(Array.isArray(list) ? list : [])
    } catch (reason) {
      setStatus({ online: false, loading: false, version: '', connections: 0, error: reason.message || '读取 FLLBot 状态失败' })
      setPlugins([])
    } finally {
      setBusy('')
    }
  }, [])

  useEffect(() => {
    let active = true
    // 只读连接信息：仅用于在连不上时给出「去服务页选目录」的提示，页面上不提供连接表单。
    fllbotApi.connection()
      .then((data) => { if (active) setConnection(data) })
      .catch(() => { if (active) setConnection(null) })
    // 放进宏任务里，避免在 effect 体内同步 setState 触发级联渲染。
    const timer = window.setTimeout(() => { if (active) refresh() }, 0)
    return () => {
      active = false
      window.clearTimeout(timer)
    }
  }, [refresh])

  useEffect(() => {
    onCountChange?.(plugins.length)
  }, [plugins.length, onCountChange])

  const enabledCount = plugins.filter((plugin) => plugin.enabled).length
  const builtinCount = plugins.filter((plugin) => plugin.builtin).length
  const handlerCount = plugins.reduce((total, plugin) => total + (Array.isArray(plugin.handlers) ? plugin.handlers.length : 0), 0)
  const statusLabel = status.loading
    ? '连接中…'
    : status.online
      ? `在线${status.version ? ` · v${status.version}` : ''}`
      : '未连接'
  const offlineHint = connection && !connection.token_configured
    ? '还没读到 FLLBot 令牌。到「服务 → FLLBot」选择 FLLBot 目录后，控制台会自动读取它的 data/admin_token.txt。'
    : connection && connection.resource_valid === false
      ? '「服务 → FLLBot」里还没有选好 FLLBot 目录，选好后这里才能读到插件。'
      : status.error || '确认 FLLBot 已启动（默认 127.0.0.1:6701）。'

  return <div className="fllbot-panel">
    <div className="plugin-summary">
      <div><span>插件总数</span><strong>{plugins.length}</strong></div>
      <div><span>已启用</span><strong>{enabledCount}</strong></div>
      <div><span>内置插件</span><strong>{builtinCount}</strong></div>
      <div><span>处理器总数</span><strong>{handlerCount}</strong></div>
    </div>

    <div className="plugin-notice plugin-notice-info">
      FLLBot 插件按运行中的实例自动发现。启用、停用、配置项和 LLM 设置都请在 FLLBot WebUI 中修改，这里只读展示。
    </div>

    <div className="plugin-list-heading">
      <div>
        <h2>已发现插件</h2>
        <span>来自运行中的 FLLBot 实例。</span>
      </div>
      <div className="plugin-list-actions">
        <span>{status.online ? (status.connections ? `${status.connections} 个 NapCat 连接` : '暂无 NapCat 连接') : statusLabel}</span>
        <button type="button" className="secondary" onClick={refresh} disabled={busy === 'refresh'}>
          <RefreshCw size={14} />刷新
        </button>
        {onOpenWebUi ? <button type="button" className="secondary" onClick={onOpenWebUi} disabled={!status.online}>
          <ExternalLink size={14} />打开 FLLBot WebUI
        </button> : null}
      </div>
    </div>

    {status.loading && !plugins.length ? <div className="plugin-empty"><Cable size={22} /><strong>正在连接 FLLBot…</strong><span>读取插件列表。</span></div> : null}

    {!status.loading && !status.online ? <div className="plugin-empty">
      <Cable size={22} />
      <strong>还没有连上 FLLBot</strong>
      <span>{offlineHint}</span>
      <div className="plugin-empty-actions">
        {onOpenService ? <button type="button" className="secondary" onClick={onOpenService}>打开 FLLBot 服务页</button> : null}
        <button type="button" className="secondary" onClick={refresh} disabled={busy === 'refresh'}>重试</button>
      </div>
    </div> : null}

    {status.online ? <div className="plugin-list">
      {plugins.length ? plugins.map((plugin) => {
        const handlers = Array.isArray(plugin.handlers) ? plugin.handlers : []
        const configCount = Array.isArray(plugin.settings) ? plugin.settings.length : 0
        const isExpanded = expanded === plugin.name
        return <article className={`plugin-row ${plugin.enabled ? 'enabled' : 'disabled'}`} key={plugin.name}>
          <div className="plugin-row-main">
            <div className="plugin-icon"><Puzzle size={18} /></div>
            <div className="plugin-row-copy">
              <div className="plugin-row-title">
                <strong>{plugin.name}</strong>
                <StatusPill label={plugin.enabled ? '已启用' : '已停用'} state={plugin.enabled ? 'green' : 'muted'} />
                {plugin.builtin ? <em className="fllbot-badge">内置</em> : null}
              </div>
              <span className="plugin-module">v{plugin.version} · {plugin.description || '未提供描述'}</span>
              <div className="fllbot-plugin-badges">
                <span className="fllbot-badge">{handlers.length} 个处理器</span>
                <span className="fllbot-badge">{configCount ? `${configCount} 项配置` : '无配置项'}</span>
                {plugin.has_readme ? <span className="fllbot-badge">含说明</span> : null}
              </div>
            </div>
            <div className="plugin-row-actions">
              {plugin.has_readme ? <button type="button" className="secondary" onClick={() => openReadme(plugin)} disabled={Boolean(busy)}>
                <BookOpen size={14} />说明
              </button> : null}
              <span className="plugin-managed">FLLBot 管理</span>
              <button
                type="button"
                className="plain-icon plugin-expand"
                onClick={() => setExpanded(isExpanded ? '' : plugin.name)}
                aria-expanded={isExpanded}
                aria-label={isExpanded ? '收起插件详情' : '展开插件详情'}
                data-tooltip={isExpanded ? '收起详情' : '查看详情'}
              >
                <ChevronDown size={16} />
              </button>
            </div>
          </div>
          {isExpanded ? <div className="plugin-details">
            <div><span>加载来源</span><strong>{plugin.builtin ? '内置插件' : '插件目录'}</strong></div>
            <div><span>模块</span><strong title={plugin.module || ''}>{plugin.module || '未提供'}</strong></div>
            <div><span>插件路径</span><strong title={plugin.path || ''}>{plugin.path || '未找到本地源码'}</strong></div>
            <div><span>处理器</span><strong>{handlers.length ? `${handlers.length} 个` : '未注册'}</strong></div>
            <div><span>配置项</span><strong>{configCount ? `${configCount} 项（在 FLLBot WebUI 修改）` : '未声明'}</strong></div>
            {handlers.length ? <div className="plugin-usage">
              <span>命令与用法</span>
              <p>{handlers.map((handler) => handler.usage || handler.name).filter(Boolean).join('、') || '未声明'}</p>
            </div> : null}
          </div> : null}
        </article>
      }) : <div className="plugin-empty"><Puzzle size={22} /><strong>FLLBot 里还没有插件</strong><span>检查 FLLBot 的 plugins 目录或内置插件开关。</span></div>}
    </div> : null}

    {readme ? <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setReadme(null)}>
      <div className="fllbot-readme-modal" role="dialog" aria-modal="true" aria-label={`${readme.plugin.name} 说明`}>
        <div className="modal-header">
          <div>
            <div className="eyebrow">插件说明</div>
            <h2>{readme.plugin.name}</h2>
            <p>v{readme.plugin.version} · {readme.plugin.description || '未提供描述'}</p>
          </div>
          <div className="fllbot-readme-actions">
            <button
              type="button"
              className={`secondary fllbot-readme-copy ${readmeCopied ? 'copied' : ''}`}
              onClick={copyReadme}
              disabled={readme.loading || Boolean(readme.error)}
              aria-label="复制插件说明全文"
            >
              {readmeCopied ? <Check size={14} /> : <Copy size={14} />}
              {readmeCopied ? '已复制' : '复制全文'}
            </button>
            <button type="button" className="modal-close" onClick={() => setReadme(null)} aria-label="关闭说明"><X size={18} /></button>
          </div>
        </div>
        <div className="fllbot-readme-body" ref={readmeBodyRef}>
          {readme.loading ? <p className="plugin-managed">正在读取 README…</p> : null}
          {readme.error ? <p className="plugin-settings-error">{readme.error}</p> : null}
          {!readme.loading && !readme.error
            ? <div className="fllbot-readme" dangerouslySetInnerHTML={{ __html: renderMarkdown(readme.content) }} />
            : null}
        </div>
      </div>
    </div> : null}
  </div>
}
