import { useEffect, useState } from 'react'
import { X } from 'lucide-react'

import { fllbotApi } from '../lib/fllbot.js'

const TRIGGERS = [
  { value: 'at', label: '群里 @ 机器人' },
  { value: 'prefix', label: '以触发词开头' },
  { value: 'always', label: '每条消息都回复' },
]

function normalize(config) {
  const trigger = String(config.trigger || 'at')
  return {
    enabled: Boolean(config.enabled),
    default: String(config.default || 'default'),
    model: String(config.model || ''),
    base_url: String(config.base_url || ''),
    trigger: TRIGGERS.some((item) => item.value === trigger) ? trigger : 'at',
    persona: String(config.persona || 'fllbot'),
    max_context_messages: Number(config.max_context_messages ?? 16),
    max_tokens: Number(config.max_tokens ?? 800),
    chunk_size: Number(config.chunk_size ?? 500),
    cooldown_seconds: Number(config.cooldown_seconds ?? 3),
    system_extra: String(config.system_extra || ''),
  }
}

/**
 * LLM 配置弹窗：读写 FLLBot 的 [llm] 段（/api/config），密钥只显示打码值，
 * 留空表示不修改。保存后由父组件刷新状态。
 */
export function FllbotLlmSettingsModal({ onClose, onSaved }) {
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [data, setData] = useState(null)
  const [values, setValues] = useState(normalize({}))
  const [apiKey, setApiKey] = useState('')

  useEffect(() => {
    let active = true
    fllbotApi.llmConfig()
      .then((payload) => {
        if (!active) return
        setData(payload)
        setValues(normalize(payload?.config || {}))
      })
      .catch((reason) => {
        if (active) setError(reason.message || '读取 LLM 配置失败')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  const update = (key, value) => setValues((current) => ({ ...current, [key]: value }))

  const save = async (event) => {
    event.preventDefault()
    if (values.enabled && (!values.model.trim() || !values.base_url.trim())) {
      setError('启用 LLM 前需要填写模型名和接口地址')
      return
    }
    setSaving(true)
    setError('')
    try {
      const payload = await fllbotApi.saveLlmConfig({ ...values, api_key: apiKey.trim() })
      setData(payload)
      setValues(normalize(payload?.config || {}))
      setApiKey('')
      onSaved?.(payload)
    } catch (reason) {
      setError(reason.message || '保存失败')
    } finally {
      setSaving(false)
    }
  }

  const providers = Array.isArray(data?.providers) ? data.providers : []
  const personas = Array.isArray(data?.personas) && data.personas.length ? data.personas : [values.persona].filter(Boolean)
  const savedKey = String(data?.config?.api_key || '')

  return <div className="modal-backdrop plugin-settings-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
    <section className="plugin-settings-modal fllbot-llm-modal" role="dialog" aria-modal="true" aria-labelledby="fllbot-llm-title">
      <div className="modal-header plugin-settings-header">
        <div>
          <div className="eyebrow">FLLBot · 大模型</div>
          <h2 id="fllbot-llm-title">LLM 配置</h2>
          <p>写入 FLLBot 的 [llm] 段，保存后立即生效（无需重启）</p>
        </div>
        <button type="button" className="modal-close" onClick={onClose} aria-label="关闭 LLM 配置"><X size={18} /></button>
      </div>

      {loading ? <div className="plugin-settings-notice">正在读取配置…</div> : null}

      {!loading ? <form className="plugin-settings-body" onSubmit={save}>
        <label className="fllbot-llm-check">
          <input type="checkbox" checked={values.enabled} onChange={(event) => update('enabled', event.target.checked)} disabled={saving} />
          <span>启用大模型对话（群聊 @ 或私聊直接说话）</span>
        </label>

        <div className="fllbot-llm-grid">
          <label className="fllbot-llm-field">
            <span>默认 provider</span>
            <select value={values.default} onChange={(event) => update('default', event.target.value)} disabled={saving}>
              {(providers.length ? providers : [{ name: 'default' }]).map((item) => (
                <option value={item.name} key={item.name}>
                  {item.name}{item.model ? ` · ${item.model}` : ''}
                </option>
              ))}
            </select>
          </label>
          <label className="fllbot-llm-field">
            <span>模型</span>
            <input value={values.model} onChange={(event) => update('model', event.target.value)} placeholder="deepseek-chat" disabled={saving} spellCheck={false} />
          </label>
          <label className="fllbot-llm-field">
            <span>接口地址</span>
            <input value={values.base_url} onChange={(event) => update('base_url', event.target.value)} placeholder="https://api.deepseek.com" disabled={saving} spellCheck={false} />
          </label>
          <label className="fllbot-llm-field">
            <span>API Key</span>
            <input
              type="password"
              value={apiKey}
              onChange={(event) => setApiKey(event.target.value)}
              placeholder={savedKey ? `已保存（${savedKey}），留空不修改` : 'sk-...'}
              autoComplete="off"
              spellCheck={false}
              disabled={saving}
            />
          </label>
          <label className="fllbot-llm-field">
            <span>触发方式</span>
            <select value={values.trigger} onChange={(event) => update('trigger', event.target.value)} disabled={saving}>
              {TRIGGERS.map((item) => <option value={item.value} key={item.value}>{item.label}</option>)}
            </select>
          </label>
          <label className="fllbot-llm-field">
            <span>人格</span>
            <select value={values.persona} onChange={(event) => update('persona', event.target.value)} disabled={saving}>
              {personas.map((name) => <option value={name} key={name}>{name}</option>)}
            </select>
          </label>
          <label className="fllbot-llm-field">
            <span>上下文条数</span>
            <input type="number" min="0" max="50" value={values.max_context_messages} onChange={(event) => update('max_context_messages', Number(event.target.value))} disabled={saving} />
          </label>
          <label className="fllbot-llm-field">
            <span>最大回复 token</span>
            <input type="number" min="64" max="8000" value={values.max_tokens} onChange={(event) => update('max_tokens', Number(event.target.value))} disabled={saving} />
          </label>
          <label className="fllbot-llm-field">
            <span>分条长度</span>
            <input type="number" min="100" max="2000" value={values.chunk_size} onChange={(event) => update('chunk_size', Number(event.target.value))} disabled={saving} />
          </label>
          <label className="fllbot-llm-field">
            <span>冷却（秒）</span>
            <input type="number" min="0" max="120" step="0.5" value={values.cooldown_seconds} onChange={(event) => update('cooldown_seconds', Number(event.target.value))} disabled={saving} />
          </label>
        </div>

        <label className="fllbot-llm-field">
          <span>附加系统提示（可选）</span>
          <textarea rows={3} value={values.system_extra} onChange={(event) => update('system_extra', event.target.value)} placeholder="追加在人格提示词之后，例如：回答尽量简短" disabled={saving} />
        </label>

        <small className="fllbot-llm-note">
          多 provider 可在 config.toml 的 [llm.providers.*] 里配置；这里只改默认 provider 的模型与地址。
        </small>

        {error ? <div className="plugin-settings-error" role="alert">{error}</div> : null}

        <div className="modal-actions">
          <button type="button" className="secondary" onClick={onClose} disabled={saving}>关闭</button>
          <button type="submit" className="action-button" disabled={saving}>{saving ? '保存中…' : '保存配置'}</button>
        </div>
      </form> : null}
    </section>
  </div>
}
