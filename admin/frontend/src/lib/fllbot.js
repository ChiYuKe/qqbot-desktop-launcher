/**
 * FLLBot 插件接入。
 *
 * 面板不能直接访问 FLLBot 的 6701 端口（CSP 只放行 6700），所以统一走
 * 管理服务的 /api/fllbot/* 代理；这里只做请求封装，以及把 FLLBot 的
 * 配置 schema 转成表单可控值的纯函数。
 *
 * FLLBot 字段类型：bool / int / float / string / text / select /
 * multiselect / list；`group_scoped` 表示该字段支持按群覆盖。
 */
import { api } from './api.js'

export const SECRET_MASK = '******'
export const DEFAULT_FLLBOT_BASE = 'http://127.0.0.1:6701'

const enc = (value) => encodeURIComponent(String(value ?? ''))

function groupQuery(groupId) {
  return groupId ? `?group_id=${encodeURIComponent(groupId)}` : ''
}

export const fllbotApi = {
  connection: () => api('/api/fllbot/connection'),
  saveConnection: (payload) => api('/api/fllbot/connection', {
    method: 'PUT',
    body: JSON.stringify(payload),
  }),
  status: () => api('/api/fllbot/status'),
  plugins: () => api('/api/fllbot/plugins'),
  groups: () => api('/api/fllbot/groups'),
  pluginSettings: (name, groupId) => api(`/api/fllbot/plugins/${enc(name)}/settings${groupQuery(groupId)}`),
  pluginReadme: (name) => api(`/api/fllbot/plugins/${enc(name)}/readme`),
  llmConfig: () => api('/api/fllbot/llm'),
  saveLlmConfig: (values) => api('/api/fllbot/llm', {
    method: 'PATCH',
    body: JSON.stringify({ values }),
  }),
  savePluginSettings: (name, values, groupId) => api(`/api/fllbot/plugins/${enc(name)}/settings`, {
    method: 'PATCH',
    body: JSON.stringify(groupId ? { values, group_id: Number(groupId) } : { values }),
  }),
  setPluginEnabled: (name, enabled, groupId) => api(`/api/fllbot/plugins/${enc(name)}/enabled`, {
    method: 'POST',
    body: JSON.stringify(groupId ? { enabled, group_id: Number(groupId) } : { enabled }),
  }),
}

/** 插件的配置字段声明；没有声明时返回空数组。 */
export function pluginSettingFields(plugin) {
  return Array.isArray(plugin?.settings) ? plugin.settings : []
}

/** 后端值 -> 表单值（数字转字符串、列表转多行文本、密文置空）。 */
export function toFormValue(field, value) {
  const current = value === undefined || value === null ? field?.default : value
  if (field?.secret && current === SECRET_MASK) return ''
  switch (field?.type) {
    case 'bool':
      return Boolean(current)
    case 'int':
    case 'float':
      return current === undefined || current === null || current === '' ? '' : String(current)
    case 'list':
      return Array.isArray(current) ? current.join('\n') : String(current ?? '')
    case 'multiselect':
      return Array.isArray(current) ? current.map(String) : []
    default:
      return current === undefined || current === null ? '' : String(current)
  }
}

/**
 * 用 schema 的默认值和接口返回值初始化整张表单。
 * @param {Array<Record<string, any>>} schema
 * @param {Record<string, any>} [values]
 * @returns {Record<string, any>}
 */
export function initialFormValues(schema, values) {
  const result = {}
  for (const field of schema || []) {
    result[field.key] = toFormValue(field, values?.[field.key])
  }
  return result
}

/** 表单值 -> 后端值。 */
export function toApiValue(field, formValue) {
  switch (field?.type) {
    case 'bool':
      return Boolean(formValue)
    case 'int': {
      const number = Number(formValue)
      return Number.isFinite(number) ? Math.trunc(number) : 0
    }
    case 'float': {
      const number = Number(formValue)
      return Number.isFinite(number) ? number : 0
    }
    case 'list':
      return String(formValue ?? '')
        .split(/\r?\n/)
        .map((item) => item.trim())
        .filter(Boolean)
    case 'multiselect':
      return Array.isArray(formValue) ? formValue.map(String) : []
    default:
      return String(formValue ?? '')
  }
}

/** 本地预校验，与后端规则保持一致；返回空字符串表示通过。 */
export function fieldError(field, value) {
  if (!field) return ''
  const label = field.label || field.key
  if (field.type === 'int' || field.type === 'float') {
    if (value === '' || value === null || value === undefined) return ''
    const number = Number(value)
    if (!Number.isFinite(number)) return `「${label}」必须是数字`
    if (field.min !== null && field.min !== undefined && number < field.min) {
      return `「${label}」不能小于 ${field.min}`
    }
    if (field.max !== null && field.max !== undefined && number > field.max) {
      return `「${label}」不能大于 ${field.max}`
    }
  }
  if (field.type === 'select' && Array.isArray(field.options) && field.options.length) {
    const allowed = field.options.map(String)
    if (!allowed.includes(String(value))) return `「${label}」取值不在可选范围内`
  }
  return ''
}

/** 群级视图下只有 group_scoped 字段可改。 */
export function isFieldEditable(field, groupId) {
  return !groupId || Boolean(field?.group_scoped)
}

/**
 * 只提交用户改动过的字段，避免把群覆盖写成整份全局值；
 * 密文留空视为“保持不变”。
 */
export function buildSettingsPatch(schema, values, dirtyKeys, groupId) {
  const patch = {}
  for (const field of schema || []) {
    if (!dirtyKeys?.has?.(field.key)) continue
    if (!isFieldEditable(field, groupId)) continue
    const raw = values?.[field.key]
    if (field.secret && String(raw ?? '').trim() === '') continue
    if ((field.type === 'int' || field.type === 'float') && String(raw ?? '').trim() === '') continue
    const error = fieldError(field, raw)
    if (error) return { patch, error }
    patch[field.key] = toApiValue(field, raw)
  }
  return { patch, error: '' }
}

export function fieldTypeLabel(field) {
  const labels = {
    bool: '开关',
    int: '整数',
    float: '小数',
    string: '文本',
    text: '多行文本',
    select: '单选',
    multiselect: '多选',
    list: '列表',
  }
  return labels[field?.type] || field?.type || '配置'
}
