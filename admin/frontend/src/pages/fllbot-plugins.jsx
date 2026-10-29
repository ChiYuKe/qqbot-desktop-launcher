import { useCallback, useEffect, useState } from 'react'
import { BookOpen, Cable, Power, Puzzle, RefreshCw, Settings, X } from 'lucide-react'
import { StatusPill } from '../components.jsx'
import { DEFAULT_FLLBOT_BASE, fllbotApi, pluginSettingFields } from '../lib/fllbot.js'
import { renderMarkdown } from '../lib/markdown.js'
import { FllbotPluginSettingsModal } from '../settings/fllbot-plugin-settings.jsx'

/**
 * FLLBot 插件页：连接本机 FLLBot，列出插件，并按其声明的 schema 配置。
 * 所有请求都走 /api/fllbot/* 代理，令牌由管理服务保管。
 */
export function FllbotPluginPanel({ onCountChange }) {
  const [connection, setConnection] = useState(null)
  const [draftBase, setDraftBase] = useState(DEFAULT_FLLBOT_BASE)
  const [draftToken, setDraftToken] = useState('')
  const [status, setStatus] = useState({ online: false, loading: true, version: '', connections: 0, error: '' })
  const [plugins, setPlugins] = useState([])
  const [groups, setGroups] = useState([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState('')
  const [savingConnection, setSavingConnection] = useState(false)
  const [settingsPlugin, setSettingsPlugin] = useState(null)
  const [readme, setReadme] = useState(null)

  const openReadme = async (plugin) => {
    setReadme({ plugin, content: '', error: '', loading: true })
    try {
      const data = await fllbotApi.pluginReadme(plugin.name)
      setReadme({ plugin, content: String(data?.content || ''), error: '', loading: false })
    } catch (reason) {
      setReadme({ plugin, content: '', error: reason.message || '读取插件说明失败', loading: false })
    }
  }

  const refresh = useCallback(async () => {
    setBusy('refresh')
    setError('')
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
        setGroups([])
        return
      }
      const [list, groupList] = await Promise.all([
        fllbotApi.plugins().catch(() => []),
        fllbotApi.groups().catch(() => []),
      ])
      setPlugins(Array.isArray(list) ? list : [])
      setGroups(Array.isArray(groupList) ? groupList : [])
    } catch (reason) {
      setStatus({ online: false, loading: false, version: '', connections: 0, error: reason.message || '读取 FLLBot 状态失败' })
      setPlugins([])
      setGroups([])
    } finally {
      setBusy('')
    }
  }, [])

  useEffect(() => {
    let active = true
    fllbotApi.connection()
      .then((data) => {
        if (!active) return
        setConnection(data)
        setDraftBase(data?.base_url || DEFAULT_FLLBOT_BASE)
        if (data?.configured) refresh()
        else setStatus((prev) => ({ ...prev, loading: false }))
      })
      .catch((reason) => {
        if (!active) return
        setError(reason.message || '读取 FLLBot 连接配置失败')
        setStatus((prev) => ({ ...prev, loading: false }))
      })
    return () => { active = false }
  }, [refresh])

  useEffect(() => {
    onCountChange?.(plugins.length)
  }, [plugins.length, onCountChange])

  const connect = async () => {
    setSavingConnection(true)
    setError('')
    try {
      const data = await fllbotApi.saveConnection({ base_url: draftBase.trim(), token: draftToken })
      setConnection(data)
      setDraftToken('')
      await refresh()
    } catch (reason) {
      setError(reason.message || '保存连接配置失败')
    } finally {
      setSavingConnection(false)
    }
  }

  const toggle = async (plugin, enabled) => {
    setBusy(`plugin:${plugin.name}`)
    setError('')
    try {
      await fllbotApi.setPluginEnabled(plugin.name, enabled)
      setPlugins((prev) => prev.map((item) => (item.name === plugin.name ? { ...item, enabled } : item)))
    } catch (reason) {
      setError(reason.message || '切换插件状态失败')
    } finally {
      setBusy('')
    }
  }

  const configuredPlugins = plugins.filter((plugin) => pluginSettingFields(plugin).length)
  const statusLabel = status.loading
    ? '连接中…'
    : status.online
      ? `在线${status.version ? ` · v${status.version}` : ''}`
      : '未连接'
  const hint = error || status.error

  return <div className="fllbot-panel">
    <section className="fllbot-connect">
      <div className="fllbot-connect-head">
        <div>
          <strong>FLLBot 后端</strong>
          <small>
            {connection?.token_source === 'file'
              ? '令牌已从 FLLBot 目录的 data/admin_token.txt 自动读取。'
              : connection?.configured
                ? '连接信息已保存在本机，令牌不会回传到页面。'
                : '首次使用：填写 FLLBot 地址与管理令牌，或先在「服务 → FLLBot」选择目录自动读取。'}
          </small>
        </div>
        <StatusPill label={statusLabel} state={status.online ? 'green' : 'muted'} />
      </div>
      <div className="fllbot-connect-row">
        <label className="fllbot-connect-field">
          <span>地址</span>
          <input
            value={draftBase}
            onChange={(event) => setDraftBase(event.target.value)}
            placeholder={DEFAULT_FLLBOT_BASE}
            spellCheck={false}
            disabled={savingConnection}
          />
        </label>
        <label className="fllbot-connect-field">
          <span>管理令牌</span>
          <input
            type="password"
            value={draftToken}
            onChange={(event) => setDraftToken(event.target.value)}
            placeholder={connection?.token_configured ? (connection?.token_source === 'file' ? '已从 FLLBot 目录自动读取' : '已保存，留空表示不修改') : 'data/admin_token.txt 中的内容'}
            autoComplete="off"
            spellCheck={false}
            disabled={savingConnection}
          />
        </label>
        <button type="button" className="action-button" onClick={connect} disabled={savingConnection}>
          {savingConnection ? '保存中…' : '保存并连接'}
        </button>
        <button type="button" className="secondary" onClick={refresh} disabled={busy === 'refresh'}>
          <RefreshCw size={14} />刷新
        </button>
      </div>
      <small className="fllbot-connect-hint">
        令牌见 FLLBot 的 data/admin_token.txt 或首次启动日志；配置「服务 → FLLBot」目录后可自动读取，手动填写的令牌由管理服务用 Windows DPAPI 加密保存。
      </small>
      {hint ? <div className="plugin-settings-error" role="alert">{hint}</div> : null}
    </section>

    <div className="plugin-summary">
      <div><span>插件总数</span><strong>{plugins.length}</strong></div>
      <div><span>已启用</span><strong>{plugins.filter((plugin) => plugin.enabled).length}</strong></div>
      <div><span>支持配置</span><strong>{configuredPlugins.length}</strong></div>
      <div><span>已登记群</span><strong>{groups.length}</strong></div>
    </div>

    <div className="plugin-list-heading">
      <div>
        <h2>FLLBot 插件</h2>
        <span>来自运行中的 FLLBot 实例；配置写入它的 SQLite。</span>
      </div>
      <span>{status.connections ? `${status.connections} 个 NapCat 连接` : '暂无 NapCat 连接'}</span>
    </div>

    {status.loading && !plugins.length ? <div className="plugin-empty"><Cable size={22} /><strong>正在连接 FLLBot…</strong><span>读取插件列表与群信息。</span></div> : null}

    {!status.loading && !status.online ? <div className="plugin-empty">
      <Cable size={22} />
      <strong>还没有连上 FLLBot</strong>
      <span>确认 FLLBot 已启动（默认 127.0.0.1:6701），再填写上面的地址与令牌。</span>
    </div> : null}

    {status.online ? <div className="plugin-list">
      {plugins.length ? plugins.map((plugin) => {
        const fields = pluginSettingFields(plugin)
        const handlers = Array.isArray(plugin.handlers) ? plugin.handlers.length : 0
        const isBusy = busy === `plugin:${plugin.name}`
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
                <span className="fllbot-badge">{fields.length} 项配置</span>
                <span className="fllbot-badge">{handlers} 个处理器</span>
              </div>
            </div>
            <div className="plugin-row-actions">
              {plugin.has_readme ? <button type="button" className="secondary" onClick={() => openReadme(plugin)} disabled={Boolean(busy)}>
                <BookOpen size={14} />说明
              </button> : null}
              {fields.length
                ? <button type="button" className="secondary" onClick={() => setSettingsPlugin(plugin)} disabled={Boolean(busy)}>
                  <Settings size={14} />配置
                </button>
                : <span className="plugin-managed">无配置项</span>}
              <button
                type="button"
                role="switch"
                aria-checked={Boolean(plugin.enabled)}
                className={`plugin-toggle ${plugin.enabled ? 'enabled' : ''}`}
                onClick={() => toggle(plugin, !plugin.enabled)}
                disabled={isBusy}
                data-tooltip={plugin.enabled ? '停用插件' : '启用插件'}
              >
                <Power size={14} />{isBusy ? '保存中' : plugin.enabled ? '停用' : '启用'}
              </button>
            </div>
          </div>
        </article>
      }) : <div className="plugin-empty"><Puzzle size={22} /><strong>FLLBot 里还没有插件</strong><span>检查 FLLBot 的 plugins 目录或内置插件开关。</span></div>}
    </div> : null}

    {settingsPlugin ? <FllbotPluginSettingsModal
      plugin={settingsPlugin}
      groups={groups}
      onClose={() => setSettingsPlugin(null)}
    /> : null}

    {readme ? <div className="modal-backdrop" onMouseDown={(event) => event.target === event.currentTarget && setReadme(null)}>
      <div className="fllbot-readme-modal" role="dialog" aria-modal="true" aria-label={`${readme.plugin.name} 说明`}>
        <div className="modal-header">
          <div>
            <div className="eyebrow">插件说明</div>
            <h2>{readme.plugin.name}</h2>
            <p>v{readme.plugin.version} · {readme.plugin.description || '未提供描述'}</p>
          </div>
          <button type="button" className="modal-close" onClick={() => setReadme(null)} aria-label="关闭说明"><X size={18} /></button>
        </div>
        <div className="fllbot-readme-body">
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
