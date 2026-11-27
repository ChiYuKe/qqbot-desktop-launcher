import { useState } from 'react'
import { Activity, ArrowLeft, ArrowUpRight, ExternalLink, KeyRound, Play, Puzzle, ShieldCheck, Square } from 'lucide-react'
import useSWR from 'swr'
import { OFFICIAL_QQBOT_WEBUI_TITLE } from '../constants.js'
import { api } from '../lib/api.js'
import { openExternal } from '../lib/bot.js'
import { EmbeddedWebUiShell } from './embedded.jsx'
import { OfficialQQBotLogs } from './official-qqbot-logs.jsx'

const endpoint = '/api/official-qqbot'
const statusLabels = {
  stopped: '已停止',
  connecting: '正在连接',
  connected: '已连接',
  reconnecting: '正在重连',
  error: '连接失败',
}

const sections = [
  { id: 'overview', label: '连接状态', icon: ShieldCheck },
  { id: 'plugins', label: '插件管理', icon: Puzzle },
  { id: 'credentials', label: '接入凭证', icon: KeyRound },
  { id: 'events', label: '运行日志', icon: Activity },
]

function useOfficialQQBot() {
  return useSWR(endpoint, path => api(path), { refreshInterval: 2000 })
}

function ConnectionStatus({ data, error }) {
  return <div className={`resource-status-card ${data?.status === 'connected' && !error ? 'ready' : 'unavailable'}`} role="status">
    <div className="resource-status-icon"><ShieldCheck size={22} /></div>
    <div>
      <strong>{error ? '管理 API 暂不可用' : statusLabels[data?.status] ?? '正在读取状态'}</strong>
      <span>{error?.message || data?.detail || 'WebSocket · 正式环境'}</span>
    </div>
  </div>
}

function GitPushPluginSettings({ config, refresh }) {
  const [webhookSecret, setWebhookSecret] = useState('')
  const [groupOpenids, setGroupOpenids] = useState(config?.group_openids || '')
  const [repository, setRepository] = useState(config?.repository || '')
  const [saving, setSaving] = useState(false)
  const [notice, setNotice] = useState('')
  const [error, setError] = useState('')

  async function save(event) {
    event.preventDefault()
    setSaving(true)
    setNotice('')
    setError('')
    try {
      await api(`${endpoint}/plugins/git-push-notifier/config`, {
        method: 'PUT',
        body: JSON.stringify({ webhook_secret: webhookSecret, group_openids: groupOpenids, repository }),
      })
      setWebhookSecret('')
      setNotice('通知配置已保存。')
      await refresh()
    } catch (failure) {
      setError(failure.message || '保存配置失败')
    } finally {
      setSaving(false)
    }
  }

  return <details className="official-qqbot-plugin-settings">
    <summary>配置 GitHub Webhook</summary>
    <form onSubmit={save}>
      <p>GitHub 推送回调地址：<code>{config?.webhook_path || '/webhooks/official-qqbot/github'}</code></p>
      <label>Webhook 密钥
        <input type="password" value={webhookSecret} onChange={event => setWebhookSecret(event.target.value)}
          autoComplete="new-password" placeholder={config?.has_webhook_secret ? '已保存，留空保持不变' : '填写 GitHub Webhook Secret'}
          required={!config?.has_webhook_secret} disabled={saving} />
      </label>
      <label>接收群 OpenID
        <textarea value={groupOpenids} onChange={event => setGroupOpenids(event.target.value)} rows={3}
          placeholder="每行一个群 OpenID" required disabled={saving} />
      </label>
      <label>仓库筛选（可选）
        <input value={repository} onChange={event => setRepository(event.target.value)}
          placeholder="owner/repository" disabled={saving} />
      </label>
      {notice && <small role="status">{notice}</small>}
      {error && <small className="official-qqbot-plugin-config-error" role="alert">{error}</small>}
      <button type="submit" className="secondary" disabled={saving}>{saving ? '保存中…' : '保存配置'}</button>
    </form>
  </details>
}

export function OfficialQQBotPage({ onBack, onOpen }) {
  const { data, error } = useOfficialQQBot()
  return <section className="resource-page">
    <header className="resource-page-header">
      <div>
        <button type="button" className="resource-back" onClick={onBack}><ArrowLeft size={14} />返回上一页</button>
        <h1>官方 QQBot</h1>
      </div>
      <button type="button" className="action-button" onClick={onOpen}>打开 WebUI<ArrowUpRight size={15} /></button>
    </header>
    <ConnectionStatus data={data} error={error} />
  </section>
}

export function OfficialQQBotWebUi({ onClose, onMinimize, section, onSectionChange }) {
  const { data, error, mutate } = useOfficialQQBot()
  const [draftAppId, setDraftAppId] = useState(null)
  const [secret, setSecret] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [actionError, setActionError] = useState('')
  const appId = draftAppId ?? data?.app_id ?? ''
  const useSavedSecret = data?.has_secret && data.app_id === appId
  const running = ['connected', 'connecting', 'reconnecting'].includes(data?.status)
  const dirty = appId !== (data?.app_id ?? '') || Boolean(secret)
  const unavailable = !data || Boolean(error)

  async function run(path, options) {
    setBusy(true)
    setNotice('')
    setActionError('')
    try {
      await mutate(() => api(endpoint + path, options), { revalidate: false })
      if (path === '/config') {
        setDraftAppId(null)
        setSecret('')
        setNotice('接入凭证已保存')
      }
    } catch (failure) {
      setActionError(failure.message)
      void mutate()
    } finally {
      setBusy(false)
    }
  }

  function save(event) {
    event.preventDefault()
    void run('/config', {
      method: 'PUT',
      body: JSON.stringify({ app_id: appId.trim(), app_secret: secret.trim() }),
    })
  }

  function togglePlugin(plugin) {
    void run(`/plugins/${plugin.id}`, {
      method: 'PUT',
      body: JSON.stringify({ enabled: !plugin.enabled }),
    })
  }

  return <EmbeddedWebUiShell title={OFFICIAL_QQBOT_WEBUI_TITLE} onClose={onClose} onMinimize={onMinimize} onRefresh={() => void mutate()}>
    <div className="official-qqbot-workspace">
      <nav className="official-qqbot-nav" aria-label="官方 QQBot 管理导航">
        <div className="official-qqbot-brand"><ShieldCheck size={20} />官方 QQBot</div>
        {sections.map(({ id, label, icon: Icon }) => <button type="button" key={id}
          aria-current={section === id ? 'page' : undefined} onClick={() => onSectionChange(id)}>
          <Icon size={17} />{label}
        </button>)}
        <button type="button" className="official-qqbot-platform" onClick={() => openExternal('https://q.qq.com/')}>
          <ExternalLink size={16} />QQ 开放平台
        </button>
      </nav>
      <main className={`official-qqbot-content${section === 'events' ? ' official-qqbot-content-logs' : ''}${section === 'plugins' ? ' official-qqbot-content-plugins' : ''}`}>
        <header className="official-qqbot-heading">
          <h1>{sections.find(item => item.id === section)?.label}</h1>
          {section === 'overview' && <button type="button" className="action-button"
            disabled={unavailable || busy || (!running && (!data.has_secret || dirty))}
            onClick={() => run(running ? '/stop' : '/start', { method: 'POST' })}>
            {running ? <Square size={15} /> : <Play size={15} />}{running ? '停止' : '启动'}
          </button>}
        </header>
        {actionError && <div className="resource-card" role="alert">{actionError}</div>}
        {section === 'overview' && <ConnectionStatus data={data} error={error} />}
        {section === 'overview' && data && !running && (!data.has_secret || dirty) && <section className="resource-card">
          <button type="button" className="secondary" onClick={() => onSectionChange('credentials')}><KeyRound size={15} />配置接入凭证</button>
        </section>}
        {section === 'plugins' && <section className="official-qqbot-plugin-area" aria-label="插件列表">
          <p className="official-qqbot-instructions">命令插件可在单聊发送命令，或在群聊 @ 机器人后发送命令；Webhook 插件接收外部推送事件。</p>
          {data?.plugins?.length ? <ul className="official-qqbot-plugins">
            {data.plugins.map(plugin => <li className="official-qqbot-plugin-card" key={plugin.id}>
              <div className="official-qqbot-plugin-title">
                <span className="official-qqbot-plugin-icon" aria-hidden="true"><Puzzle size={18} /></span>
                <div>
                  <h2>{plugin.name}</h2>
                  <code>{plugin.command || 'GitHub Webhook'}</code>
                </div>
              </div>
              <p className="official-qqbot-plugin-description">{plugin.description}</p>
              {plugin.last_result && <small className="official-qqbot-plugin-result" data-status={plugin.last_result.status}>
                {plugin.last_result.detail} · {new Date(plugin.last_result.time).toLocaleTimeString()}
              </small>}
              {plugin.id === 'git-push-notifier' && <GitPushPluginSettings config={data?.git_push_config} refresh={mutate} />}
              <div className="official-qqbot-plugin-actions">
                <span>{plugin.enabled ? '已启用' : '已停用'}</span>
                <button type="button" className="secondary" disabled={busy || unavailable}
                  aria-label={`${plugin.enabled ? '停用' : '启用'}${plugin.name}`}
                  onClick={() => togglePlugin(plugin)}>{plugin.enabled ? '停用' : '启用'}</button>
              </div>
            </li>)}
          </ul> : <p className="official-qqbot-empty">{data?.plugins ? '暂无插件' : data ? '请重启管理服务以加载插件。' : '等待管理服务'}</p>}
        </section>}
        {section === 'credentials' && <section className="resource-card">
          <p className="official-qqbot-instructions">在开放平台的「开发设置」获取凭证，并确认事件订阅方式为 WebSocket。</p>
          <form onSubmit={save} className="official-qqbot-form">
            <label>AppID
              <input value={appId} onChange={event => setDraftAppId(event.target.value)} inputMode="numeric"
                pattern="[0-9]{1,32}" maxLength={32} required disabled={unavailable || busy || running} />
            </label>
            <label>AppSecret
              <input type="password" value={secret} onChange={event => setSecret(event.target.value)} autoComplete="new-password"
                maxLength={256} placeholder={useSavedSecret ? '已保存，可留空' : '输入 AppSecret'}
                required={!useSavedSecret} disabled={unavailable || busy || running} />
            </label>
            <div className="resource-actions">
              <button type="submit" className="secondary" disabled={unavailable || busy || running || !dirty}>保存凭证</button>
              {notice && <span role="status">{notice}</span>}
            </div>
          </form>
        </section>}
        {section === 'events' && <OfficialQQBotLogs data={data} error={error} />}
      </main>
    </div>
  </EmbeddedWebUiShell>
}
