import { useEffect, useMemo, useState } from 'react'
import { Info, X } from 'lucide-react'
import {
  buildSettingsPatch,
  fieldTypeLabel,
  fllbotApi,
  initialFormValues,
  isFieldEditable,
  pluginSettingFields,
} from '../lib/fllbot.js'
import { SettingsSelect, SettingsToggle } from './controls.jsx'

/**
 * FLLBot 插件配置弹窗：完全由插件声明的 schema 驱动渲染。
 *
 * 支持 bool / int / float / string / text / select / multiselect / list，
 * 以及 secret（密文不回显）与 group_scoped（可切换群级覆盖）。
 */
export function FllbotPluginSettingsModal({ plugin, groups = [], onClose }) {
  const schema = useMemo(() => pluginSettingFields(plugin), [plugin])
  const [groupId, setGroupId] = useState('')
  const [values, setValues] = useState(() => initialFormValues(schema))
  const [dirty, setDirty] = useState(() => new Set())
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  const groupOptions = useMemo(() => [
    { value: '', label: '全局默认', description: '对所有群生效' },
    ...groups.map((group) => ({
      value: String(group.group_id),
      label: `群 ${group.group_id}`,
      description: group.enabled === false ? '机器人已在本群停用' : '机器人已在本群启用',
    })),
  ], [groups])

  useEffect(() => {
    let active = true
    setLoading(true)
    setError('')
    setNotice('')
    fllbotApi.pluginSettings(plugin.name, groupId || undefined)
      .then((data) => {
        if (!active) return
        setValues(initialFormValues(schema, data?.values))
        setDirty(new Set())
      })
      .catch((reason) => {
        if (active) setError(reason.message || '读取插件配置失败')
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => { active = false }
  }, [plugin.name, groupId, schema])

  const update = (key, value) => {
    setValues((prev) => ({ ...prev, [key]: value }))
    setDirty((prev) => new Set(prev).add(key))
  }

  const save = async (event) => {
    event.preventDefault()
    const { patch, error: invalid } = buildSettingsPatch(schema, values, dirty, groupId)
    if (invalid) {
      setError(invalid)
      return
    }
    if (!Object.keys(patch).length) {
      setNotice('没有需要保存的修改')
      return
    }
    setSaving(true)
    setError('')
    setNotice('')
    try {
      await fllbotApi.savePluginSettings(plugin.name, patch, groupId || undefined)
      setDirty(new Set())
      setNotice(groupId ? `已保存群 ${groupId} 的覆盖配置` : '配置已保存')
    } catch (reason) {
      setError(reason.message || '保存插件配置失败')
    } finally {
      setSaving(false)
    }
  }

  return <div className="modal-backdrop plugin-settings-backdrop" onMouseDown={(event) => event.target === event.currentTarget && onClose()}>
    <section className="plugin-settings-modal fllbot-settings-modal" role="dialog" aria-modal="true" aria-labelledby="fllbot-settings-title">
      <div className="modal-header plugin-settings-header">
        <div>
          <div className="eyebrow">FLLBot 插件配置</div>
          <h2 id="fllbot-settings-title">{plugin.name}</h2>
          <p>v{plugin.version} · 保存后写入 FLLBot 的 SQLite，实时生效</p>
        </div>
        <button type="button" className="modal-close" onClick={onClose} aria-label="关闭插件配置"><X size={18} /></button>
      </div>

      <div className="plugin-settings-body">
        <div className="fllbot-settings-scope">
          <span>生效范围</span>
          <SettingsSelect
            value={groupId}
            onChange={setGroupId}
            options={groupOptions}
            disabled={saving}
            ariaLabel="配置生效范围"
          />
          <small>
            {groupId
              ? '群级视图：只有标记「支持按群」的字段会写入本群，其余字段请切换回全局修改。'
              : '全局视图：未单独覆盖的群都使用这里的值。'}
          </small>
        </div>

        {loading ? <div className="plugin-settings-notice">正在读取配置…</div> : null}

        {!loading && !schema.length ? <div className="plugin-settings-notice">这个插件没有声明可配置项。</div> : null}

        {!loading && schema.length ? <form className="plugin-settings-form" onSubmit={save}>
          {schema.map((field) => (
            <FllbotField
              key={field.key}
              field={field}
              groupId={groupId}
              value={values[field.key]}
              disabled={saving}
              onChange={update}
            />
          ))}
          {notice ? <div className="plugin-settings-notice" role="status">{notice}</div> : null}
          {error ? <div className="plugin-settings-error" role="alert">{error}</div> : null}
          <div className="modal-actions">
            <button type="button" className="secondary" onClick={onClose} disabled={saving}>关闭</button>
            <button type="submit" className="action-button" disabled={saving || !dirty.size}>
              {saving ? '保存中…' : dirty.size ? `保存 ${dirty.size} 项修改` : '保存配置'}
            </button>
          </div>
        </form> : null}
      </div>
    </section>
  </div>
}

function FllbotField({ field, groupId, value, disabled, onChange }) {
  const label = field.label || field.key
  const editable = isFieldEditable(field, groupId)
  const locked = !editable
  const badges = [
    fieldTypeLabel(field),
    field.group_scoped ? '支持按群' : '',
    field.secret ? '密文' : '',
  ].filter(Boolean)

  return <div className={`fllbot-field ${locked ? 'fllbot-field-locked' : ''}`}>
    <div className="fllbot-field-head">
      <span>{label}</span>
      <span className="fllbot-field-badges">{badges.map((badge) => <em key={badge}>{badge}</em>)}</span>
    </div>
    <FllbotFieldControl
      field={field}
      value={value}
      disabled={disabled || locked}
      onChange={(next) => onChange(field.key, next)}
    />
    {field.description ? <small>{field.description}</small> : null}
    {locked ? <small className="fllbot-field-lock-note"><Info size={12} /> 该字段只支持全局配置，切换到「全局默认」后修改。</small> : null}
  </div>
}

function FllbotFieldControl({ field, value, disabled, onChange }) {
  switch (field.type) {
    case 'bool':
      return <SettingsToggle checked={Boolean(value)} onChange={onChange} label={field.label || field.key} />
    case 'int':
    case 'float':
      return <input
        type="number"
        value={String(value ?? '')}
        min={field.min ?? undefined}
        max={field.max ?? undefined}
        step={field.type === 'float' ? 'any' : 1}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        placeholder={String(field.default ?? '')}
      />
    case 'select':
      return <SettingsSelect
        value={String(value ?? '')}
        onChange={onChange}
        options={(field.options || []).map((option) => ({ value: String(option), label: String(option) }))}
        disabled={disabled}
        ariaLabel={`选择${field.label || field.key}`}
      />
    case 'multiselect': {
      const selected = new Set(Array.isArray(value) ? value.map(String) : [])
      const options = Array.isArray(field.options) ? field.options.map(String) : []
      return <div className="fllbot-multiselect">
        {options.length ? options.map((option) => <label key={option} className={disabled ? 'disabled' : ''}>
          <input
            type="checkbox"
            checked={selected.has(option)}
            disabled={disabled}
            onChange={(event) => {
              const next = new Set(selected)
              if (event.target.checked) next.add(option)
              else next.delete(option)
              onChange([...next])
            }}
          />
          {option}
        </label>) : <small>插件没有提供可选项。</small>}
      </div>
    }
    case 'list':
      return <textarea
        rows={4}
        value={String(value ?? '')}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        placeholder="每行一个，例如：广告"
      />
    case 'text':
      return <textarea
        rows={4}
        value={String(value ?? '')}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        placeholder={String(field.default ?? '')}
      />
    case 'string':
    default:
      return <input
        type={field.secret ? 'password' : 'text'}
        value={String(value ?? '')}
        onChange={(event) => onChange(event.target.value)}
        disabled={disabled}
        spellCheck={false}
        autoComplete={field.secret ? 'new-password' : 'off'}
        placeholder={field.secret ? '留空表示不修改已保存的值' : String(field.default ?? '')}
      />
  }
}
