import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity, Bell, Bot, Cable, ChevronDown, CircleHelp, Ellipsis, LayoutDashboard, Loader2, Puzzle, Server, Settings, ShieldCheck, SquareTerminal, UserRound,
} from 'lucide-react'
import { api, dashboardApi, DASHBOARD_POLL_INTERVAL_MS } from '../lib/api.js'
import { EMPTY_PLUGIN_FRAMEWORKS, astrbotDashboardPort, normalizePluginFrameworks, openExternal, webUiTarget } from '../lib/bot.js'
import { isCurrentSessionLog, mergeCurrentSessionLogs, orderCurrentSessionLogs, resolveQuickLoginCommand } from '../lib/logs.js'
import { deriveStatsFromLogs } from '../lib/stats.js'
import {
  PLUGIN_FRAMEWORK_FAVORITE_KEYS, FAVORITES_STORAGE_KEY,
  OFFICIAL_QQBOT_PAGE, OFFICIAL_QQBOT_WEBUI_TITLE, OFFICIAL_RESOURCE_URLS, RESOURCE_SETUP_POLL_INTERVAL_MS,
  SECONDARY_PAGE_NAMES, fallbackBots, fallbackLogs, fallbackStats,
  favoritePageDefinitions, isNotificationActive,
} from '../constants.js'
import { CreateAccountModal, DeleteAccountModal, HelpModal, NavItem, NotificationCenterModal, WebUiMenuItem, WindowControls } from '../components.jsx'
import { AccountWorkspace } from '../pages/account.jsx'
import { EmbeddedWebUiBubble, EmbeddedWebUiPage } from '../pages/embedded.jsx'
import { OverviewPage } from '../pages/overview.jsx'
import { OfficialQQBotPage, OfficialQQBotWebUi } from '../pages/official-qqbot.jsx'
import { PluginPage } from '../pages/plugins.jsx'
import { ResourcePage, ResourceSetupModal } from '../pages/resources.jsx'
import { PlaceholderPage, RuntimeStatusPage } from '../pages/runtime.jsx'
import { SettingsPage } from '../settings/index.jsx'
import { collectPluginNavItems, fetchPlugins, getPluginPageComponent, getPluginWebUiItems, initPluginHost, setPluginEnabled, subscribePlugins, unloadPlugin } from '../lib/console-plugins.js'

import { useAppearance } from '../hooks/useAppearance.js'
import { useNotifications } from '../hooks/useNotifications.js'
import { PluginPageShell } from './PluginPageShell.jsx'

const getPluginFrameworkByFavoriteKey = (key) => Object.entries(PLUGIN_FRAMEWORK_FAVORITE_KEYS).find(([, favoriteKey]) => favoriteKey === key)?.[0] || ''

// 侧边栏「服务」页面 → 资源类型；新增资源在这里登记即可。
const RESOURCE_PAGE_KINDS = { NapCat: 'napcat', NoneBot: 'nonebot', AstrBot: 'astrbot', FLLBot: 'fllbot' }

export function App() {
  const [bots, setBots] = useState(fallbackBots)
  const [system, setSystem] = useState({ cpu: 0, memory: 0, running_bots: 0 })
  const [stats, setStats] = useState(fallbackStats)
  const [napcat, setNapcat] = useState({ available: false, running: 0 })
  const [resources, setResources] = useState(null)
  const [pluginFrameworks, setPluginFrameworks] = useState(EMPTY_PLUGIN_FRAMEWORKS)
  const [resourceSetup, setResourceSetup] = useState(null)
  const [resourceSetupOpen, setResourceSetupOpen] = useState(false)
  const [logs, setLogs] = useState(fallbackLogs)
  const [active, setActive] = useState('QQ 账号')
  const [selectedBotId, setSelectedBotId] = useState('')
  const [toast, setToast] = useState('')
  const [refreshing, setRefreshing] = useState(false)
  const [busy, setBusy] = useState('')
  const [createOpen, setCreateOpen] = useState(false)
  const [creating, setCreating] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)
  const [logsPaused, setLogsPaused] = useState(false)
  const [moreMenuOpen, setMoreMenuOpen] = useState(false)
  const [helpOpen, setHelpOpen] = useState(false)
  const moreMenuRef = useRef(null)
  useEffect(() => {
    if (!moreMenuOpen) return
    const onDocClick = (event) => {
      if (moreMenuRef.current && !moreMenuRef.current.contains(event.target)) setMoreMenuOpen(false)
    }
    document.addEventListener('mousedown', onDocClick)
    return () => document.removeEventListener('mousedown', onDocClick)
  }, [moreMenuOpen])
  const [newAccount, setNewAccount] = useState({ name: '', qq: '', port: '', framework: 'nonebot', napcatPort: '', password: '' })
  const [online, setOnline] = useState(false)
  const [webUiMenuOpen, setWebUiMenuOpen] = useState(false)
  const [embeddedWebUi, setEmbeddedWebUi] = useState(null)
  const [embeddedWebUiMinimized, setEmbeddedWebUiMinimized] = useState(false)
  const [officialWebUiSection, setOfficialWebUiSection] = useState('overview')
  const [webUiLaunching, setWebUiLaunching] = useState('')
  const [fllbotWebUi, setFllbotWebUi] = useState(null)
  useEffect(() => {
    let active = true
    api('/api/fllbot/webui')
      .then((data) => { if (active) setFllbotWebUi(data) })
      .catch(() => { if (active) setFllbotWebUi(null) })
    return () => { active = false }
  }, [])
  const [notificationOpen, setNotificationOpen] = useState(false)
  const returnPageRef = useRef('QQ 账号')
  const dashboardLoadingRef = useRef(false)
  const webUiMenuRef = useRef(null)
  const resourceSetupAutoOpenedRef = useRef(false)
  const { theme, setTheme, themePackage, setThemePackage, font, setFont, preferences, updatePreference } = useAppearance()
  const { notificationState, markAllRead } = useNotifications(preferences.notificationsEnabled)
  const [favoriteKeys, setFavoriteKeys] = useState(() => {
    try {
      const saved = window.localStorage.getItem(FAVORITES_STORAGE_KEY)
      const parsed = saved ? JSON.parse(saved) : null
      return Array.isArray(parsed) ? parsed : []
    } catch {
      return []
    }
  })
  const [consolePlugins, setConsolePlugins] = useState([])
  const [pluginNavItems, setPluginNavItems] = useState([])
  const [pluginFramework, setPluginFramework] = useState('nonebot')
  // 插件脚本异步注册完成后通过 setPluginVersion 触发重渲染；值本身不被读取。
  const [, setPluginVersion] = useState(0)

  useEffect(() => {
    if (favoriteKeys !== null) window.localStorage.setItem(FAVORITES_STORAGE_KEY, JSON.stringify(favoriteKeys))
  }, [favoriteKeys])

  useEffect(() => {
    let disposed = false
    const unsubscribe = subscribePlugins(() => {
      if (!disposed) setPluginVersion((version) => version + 1)
    })
    ;(async () => {
      const manifests = await fetchPlugins(api)
      if (disposed) return
      setConsolePlugins(manifests)
      setPluginNavItems(collectPluginNavItems(manifests))
      initPluginHost(manifests)
    })()
    return () => {
      disposed = true
      unsubscribe()
    }
  }, [])

  useEffect(() => {
    if (!webUiMenuOpen) return undefined
    const closeMenu = (event) => {
      if (!webUiMenuRef.current?.contains(event.target)) setWebUiMenuOpen(false)
    }
    const closeOnEscape = (event) => {
      if (event.key === 'Escape') setWebUiMenuOpen(false)
    }
    document.addEventListener('pointerdown', closeMenu)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeMenu)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [webUiMenuOpen])

  useEffect(() => {
    if (!notificationOpen) return undefined
    const closeOnEscape = (event) => {
      if (event.key === 'Escape') setNotificationOpen(false)
    }
    document.addEventListener('keydown', closeOnEscape)
    return () => document.removeEventListener('keydown', closeOnEscape)
  }, [notificationOpen])

  const notify = useCallback((message) => {
    setToast(message)
    window.setTimeout(() => setToast(''), 2400)
  }, [])

  const loadDashboard = useCallback(async (showToast = false) => {
    if (dashboardLoadingRef.current) return
    dashboardLoadingRef.current = true
    try {
      const results = await Promise.allSettled([
        dashboardApi('/api/bots'), dashboardApi('/api/system'), dashboardApi('/api/logs'), dashboardApi('/api/napcat'), dashboardApi('/api/runtime/resources'),
        dashboardApi('/api/plugins'),
      ])
      const [botResult, systemResult, logResult, napcatResult, resourceResult, pluginResult] = results
      const botData = botResult.status === 'fulfilled' ? botResult.value : null
      const systemData = systemResult.status === 'fulfilled' ? systemResult.value : null
      const logData = logResult.status === 'fulfilled' ? logResult.value : null
      const napcatData = napcatResult.status === 'fulfilled' ? napcatResult.value : null
      const resourceData = resourceResult.status === 'fulfilled' ? resourceResult.value : null
      const pluginData = pluginResult.status === 'fulfilled' ? pluginResult.value : null

      if (botData) setBots(Array.isArray(botData) ? botData : [])
      if (systemData && typeof systemData === 'object' && !Array.isArray(systemData)) setSystem(systemData)
      if (logData && !logsPaused && Array.isArray(logData)) {
        setLogs((current) => logData.length
          ? mergeCurrentSessionLogs(current, orderCurrentSessionLogs(logData))
          : fallbackLogs)
      }
      if (napcatData && typeof napcatData === 'object' && !Array.isArray(napcatData)) setNapcat(napcatData)
      if (resourceData && typeof resourceData === 'object' && !Array.isArray(resourceData)) {
        setResources(resourceData)
        if (!resourceSetupAutoOpenedRef.current && !resourceData.initialized) {
          resourceSetupAutoOpenedRef.current = true
          setResourceSetupOpen(true)
        }
      }
      if (pluginData) {
        const normalizedPlugins = normalizePluginFrameworks(pluginData)
        setPluginFrameworks(normalizedPlugins)
      }

      const reachable = results.slice(0, 5).some((result) => result.status === 'fulfilled')
      setOnline(reachable)
      if (logData && botData) {
        try {
          const statsData = await dashboardApi('/api/stats')
          setStats(statsData && typeof statsData === 'object' && !Array.isArray(statsData) ? statsData : fallbackStats)
        } catch {
          setStats(deriveStatsFromLogs(logData, botData))
        }
      }
      if (showToast) notify(reachable ? '状态已刷新' : '管理 API 不可用')
    } finally {
      dashboardLoadingRef.current = false
    }
  }, [logsPaused, notify])

  const clearLogs = async () => {
    try {
      await api('/api/logs/clear', { method: 'POST' })
      setLogs([])
      notify('历史日志已清空')
    } catch (error) {
      notify(`清空日志失败：${error.message}`)
    }
  }

  useEffect(() => {
    loadDashboard()
    if (!preferences.autoRefresh) return undefined
    const timer = window.setInterval(() => loadDashboard(), DASHBOARD_POLL_INTERVAL_MS)
    return () => window.clearInterval(timer)
  }, [loadDashboard, preferences.autoRefresh])

  useEffect(() => {
    const host = window.location.hostname || '127.0.0.1'
    let socket
    let retryTimer
    let connecting = false
    let disposed = false

    const scheduleReconnect = () => {
      if (disposed || retryTimer) return
      retryTimer = window.setTimeout(() => {
        retryTimer = null
        void connect()
      }, 3000)
    }

    const connect = async () => {
      if (disposed || connecting) return
      connecting = true
      try {
        const { ticket } = await api('/api/ws/ticket', { method: 'POST' })
        if (disposed || !ticket) return
        socket = new WebSocket(`ws://${host}:6700/ws/events?ticket=${encodeURIComponent(ticket)}`)
        socket.onopen = () => setOnline(true)
        socket.onmessage = (message) => {
          try {
            const payload = JSON.parse(message.data)
            if (logsPaused) return
            if (payload.type === 'snapshot') setLogs((current) => mergeCurrentSessionLogs(current, orderCurrentSessionLogs(payload.logs || [])))
            if (payload.type === 'event' && payload.data && isCurrentSessionLog(payload.data)) setLogs((current) => mergeCurrentSessionLogs(current, [payload.data]))
          } catch {
            // Ignore malformed events; the polling fallback remains active.
          }
        }
        socket.onclose = () => {
          setOnline(false)
          scheduleReconnect()
        }
        socket.onerror = () => socket.close()
      } catch {
        setOnline(false)
        scheduleReconnect()
      } finally {
        connecting = false
      }
    }

    void connect()
    return () => {
      disposed = true
      window.clearTimeout(retryTimer)
      socket?.close()
    }
  }, [logsPaused])

  const selectedBot = useMemo(
    () => bots.find((bot) => bot.id === selectedBotId) || bots[0] || null,
    [bots, selectedBotId],
  )

  const openFllbotWebUi = async () => {
    setWebUiMenuOpen(false)
    setWebUiLaunching('FLLBot WebUI')
    try {
      const target = await api('/api/fllbot/webui')
      setFllbotWebUi(target)
      if (!target?.available || !target?.url) throw new Error(target?.reason || 'FLLBot WebUI 暂不可用')
      const resolvedTheme = document.documentElement.dataset.theme
      const url = resolvedTheme === 'light' || resolvedTheme === 'dark' ? `${target.url}&theme=${resolvedTheme}` : target.url
      setEmbeddedWebUiMinimized(false)
      setEmbeddedWebUi({ url, title: 'FLLBot WebUI', kind: 'fllbot', port: target.port })
    } catch (error) {
      notify(error.message || '无法打开 FLLBot WebUI')
    } finally {
      setWebUiLaunching('')
    }
  }

  const openWebUi = async (kind, botOverride = selectedBot) => {
    const target = webUiTarget(botOverride, kind)
    if (!target) return
    setWebUiMenuOpen(false)
    let resolvedTarget = target
    if (kind === 'napcat' && botOverride) {
      try {
        const credentials = await api(`/api/bots/${botOverride.id}/napcat/webui`)
        if (credentials.url) resolvedTarget = { ...target, url: credentials.url }
        if (!credentials.available) notify('暂时没有找到 NapCat Token，请先启动一次 NapCat')
      } catch (error) {
        notify(`NapCat 登录信息读取失败：${error.message}`)
      }
    }
    if (kind === 'astrbot' && botOverride) {
      try {
        const credentials = await api(`/api/bots/${botOverride.id}/astrbot/webui`)
        if (credentials.url) resolvedTarget = { ...target, url: credentials.url }
        if (!credentials.available) notify('AstrBot WebUI 暂时不可用，请先启动一次 AstrBot')
      } catch (error) {
        notify(`AstrBot 登录信息读取失败：${error.message}`)
      }
    }
    setEmbeddedWebUiMinimized(false)
    setEmbeddedWebUi({ ...resolvedTarget, kind, botId: botOverride?.id || '' })
  }

  const launchPluginWebUi = async (item) => {
    setWebUiMenuOpen(false)
    setWebUiLaunching(item.label)
    try {
      const target = await item.onClick()
      if (!target?.url) throw new Error('插件没有返回可打开的 WebUI 地址')
      setEmbeddedWebUiMinimized(false)
      setEmbeddedWebUi({ ...target, title: target.title || item.label, kind: target.kind || 'plugin', pluginId: item.pluginId })
    } catch (error) {
      notify(`打开${item.label}失败：${error.message}`)
    } finally {
      setWebUiLaunching('')
    }
  }

  const action = async (bot, actionName, label) => {
    if (actionName === 'more') {
      notify(`已打开「${bot.name}」更多操作`)
      return
    }
    setBusy(`${bot.id}:${actionName}`)
    try {
      const result = await api(`/api/bots/${bot.id}/${actionName}`, { method: 'POST' })
      await loadDashboard()
      notify(result.operation_id ? `已提交${label}账号「${bot.name}」，后台处理中` : `${label}了账号「${bot.name}」`)
    } catch (error) {
      notify(`操作失败：${error.message}`)
    } finally {
      setBusy('')
    }
  }

  const createAccount = async (event) => {
    event.preventDefault()
    setCreating(true)
    try {
      await api('/api/bots', {
        method: 'POST',
        body: JSON.stringify({ name: newAccount.name, qq: newAccount.qq, port: Number(newAccount.port), framework: newAccount.framework, napcat_port: newAccount.napcatPort ? Number(newAccount.napcatPort) : null, password: newAccount.password || null }),
      })
      setNewAccount({ name: '', qq: '', port: '', framework: 'nonebot', napcatPort: '', password: '' })
      setCreateOpen(false)
      await loadDashboard()
      notify('账号创建成功')
    } catch (error) {
      notify(`创建失败：${error.message}`)
    } finally {
      setCreating(false)
    }
  }

  const closeCreateModal = () => {
    if (creating) return
    setCreateOpen(false)
    setNewAccount({ name: '', qq: '', port: '', framework: 'nonebot', napcatPort: '', password: '' })
  }

  const deleteAccount = async () => {
    if (!deleteTarget) return
    setDeleting(true)
    try {
      await api(`/api/bots/${deleteTarget.id}`, { method: 'DELETE' })
      setDeleteTarget(null)
      setSelectedBotId('')
      await loadDashboard()
      notify(`账号「${deleteTarget.name}」已删除`)
    } catch (error) {
      notify(`删除失败：${error.message}`)
    } finally {
      setDeleting(false)
    }
  }

  const refreshConsolePluginList = async () => {
    try {
      const data = await api('/api/console-plugins')
      const manifests = Array.isArray(data?.plugins) ? data.plugins : []
      const enabledIds = new Set(manifests.filter((item) => item.enabled !== false).map((item) => item.id))
      consolePlugins.forEach((plugin) => {
        if (!enabledIds.has(plugin.id)) unloadPlugin(plugin.id)
      })
      setConsolePlugins(manifests)
      setPluginNavItems(collectPluginNavItems(manifests))
      initPluginHost(manifests)
      return true
    } catch (error) {
      notify(`控制台插件刷新失败：${error.message}`)
      return false
    }
  }

  const refresh = async () => {
    setRefreshing(true)
    try {
      const [, pluginsRefreshed] = await Promise.all([loadDashboard(), refreshConsolePluginList()])
      if (pluginsRefreshed) notify('状态和插件列表已刷新')
    } finally {
      setRefreshing(false)
    }
  }

  const sendCommand = async (bot, command, currentLogs) => {
    const resolvedCommand = resolveQuickLoginCommand(command, currentLogs)
    await api(`/api/bots/${bot.id}/command`, {
      method: 'POST',
      body: JSON.stringify({ command: resolvedCommand }),
    })
    await loadDashboard()
    notify(resolvedCommand === command ? `已发送指令：${command}` : `已发送快速登录：${command}`)
  }

  const savePassword = async (bot, password) => {
    await api(`/api/bots/${bot.id}/password`, {
      method: 'PUT',
      body: JSON.stringify({ password: password || null }),
    })
    await loadDashboard()
    notify(password ? '密码回退已保存，重启 Bot 后生效' : '密码回退已清除')
  }

  const savePort = async (bot, port) => {
    await api(`/api/bots/${bot.id}/port`, {
      method: 'PUT',
      body: JSON.stringify({ port }),
    })
    await loadDashboard()
    notify(`OneBot 端口已保存为 ${port}，重启 Bot 后生效`)
  }

  const saveFramework = async (bot, framework) => {
    await api(`/api/bots/${bot.id}/framework`, {
      method: 'PUT',
      body: JSON.stringify({ framework }),
    })
    await loadDashboard()
    notify(`机器人框架已切换为 ${framework === 'astrbot' ? 'AstrBot' : 'NoneBot'}，重启 Bot 后生效`)
  }

  const saveNapcatPort = async (bot, port) => {
    await api(`/api/bots/${bot.id}/napcat-port`, {
      method: 'PUT',
      body: JSON.stringify({ port }),
    })
    await loadDashboard()
    notify(`NapCat WebUI 端口已保存为 ${port}，重启 Bot 后生效`)
  }

  const selectResource = async (kind) => {
    const selectedPath = await window.fileDialog?.selectDirectory(kind)
    const labels = { napcat: 'NapCat', nonebot: 'NoneBot', astrbot: 'AstrBot' }
    const path = selectedPath || window.prompt(`请输入 ${labels[kind] || kind} 目录路径`)
    if (!path) return
    try {
      await api(`/api/runtime/resources/${kind}`, { method: 'PUT', body: JSON.stringify({ path }) })
      await loadDashboard()
      notify(`${labels[kind] || kind} 目录已保存`)
    } catch (error) {
      notify(`目录设置失败：${error.message}`)
    }
  }

  const togglePlugin = async (plugin, enabled) => {
    setBusy(`plugin:${plugin.plugin_id}`)
    try {
      const result = await api(`/api/plugins/${encodeURIComponent(plugin.plugin_id)}`, {
        method: 'PUT',
        body: JSON.stringify({ enabled }),
      })
      const normalizedPlugins = normalizePluginFrameworks(result)
      setPluginFrameworks(normalizedPlugins)
      notify(`${enabled ? '已启用' : '已停用'}插件「${plugin.name}」，重启 Bot 后生效`)
    } catch (error) {
      notify(`插件设置失败：${error.message}`)
    } finally {
      setBusy('')
    }
  }

  const toggleConsolePlugin = async (plugin, enabled) => {
    setBusy(`console-plugin:${plugin.id}`)
    try {
      const manifests = await setPluginEnabled(api, plugin.id, enabled)
      setConsolePlugins(manifests)
      setPluginNavItems(collectPluginNavItems(manifests))
      if (enabled) {
        // 重新启用：加载该插件的前端脚本（unloadPlugin 已清除其缓存）。
        initPluginHost(manifests.filter((item) => item.id === plugin.id))
      } else {
        // 停用：注销组件、移除脚本；若正停留在其页面则退回插件管理。
        unloadPlugin(plugin.id)
        if (pluginNavItems.some((item) => item.pluginId === plugin.id && item.key === active)) {
          navigate('插件管理')
        }
        // 如果该插件的 WebUI 正在嵌入显示（包括悬浮球），一并关闭。
        if (embeddedWebUi?.pluginId === plugin.id) {
          setEmbeddedWebUi(null)
          setEmbeddedWebUiMinimized(false)
        }
      }
      notify(`${enabled ? '已启用' : '已停用'}控制台插件「${plugin.name}」`)
    } catch (error) {
      notify(`插件设置失败：${error.message}`)
    } finally {
      setBusy('')
    }
  }

  const installConsolePluginFromGit = async (payload) => {
    setBusy('console-plugin-install')
    try {
      const result = await api('/api/console-plugins/install-git', {
        method: 'POST',
        body: JSON.stringify(payload),
      })
      const manifests = Array.isArray(result.plugins) ? result.plugins : await fetchPlugins(api)
      const installedId = result.plugin?.id
      if (installedId) unloadPlugin(installedId)
      setConsolePlugins(manifests)
      setPluginNavItems(collectPluginNavItems(manifests))
      if (installedId) initPluginHost(manifests.filter((item) => item.id === installedId))
      notify(result.replaced ? `控制台插件「${result.plugin?.name || installedId}」已更新` : `控制台插件「${result.plugin?.name || installedId}」已安装${result.restart_required ? '，重启管理服务后加载后端' : ''}`)
      return result
    } catch (error) {
      notify(`Git 插件安装失败：${error.message}`)
      throw error
    } finally {
      setBusy('')
    }
  }

  const unreadNotificationCount = preferences.notificationsEnabled
    ? notificationState.items.filter((item) => !item.read && isNotificationActive(item)).length
    : 0
  const openNotificationCenter = () => {
    if (!preferences.notificationsEnabled) {
      notify('通知已关闭，可在设置中重新开启')
      return
    }
    setNotificationOpen(true)
    markAllRead()
  }

  const isFavorite = (key) => (favoriteKeys || []).includes(key)

  const toggleFavorite = (key) => {
    const currentlyFavorite = isFavorite(key)
    const label = key.startsWith('bot:') ? bots.find((bot) => `bot:${bot.id}` === key)?.name || '账号' : favoritePageDefinitions.find((item) => item.key === key)?.label || '页面'
    setFavoriteKeys((current) => {
      const favorites = current || []
      return currentlyFavorite ? favorites.filter((item) => item !== key) : [...favorites, key]
    })
    notify(currentlyFavorite ? `已取消收藏「${label}」` : `已收藏「${label}」`)
  }

  const favoriteBots = useMemo(() => bots.filter((bot) => (favoriteKeys || []).includes(`bot:${bot.id}`)), [bots, favoriteKeys])
  const favoritePages = useMemo(() => {
    const allPageDefinitions = [...favoritePageDefinitions, ...pluginNavItems]
    return allPageDefinitions.filter((item) => (favoriteKeys || []).includes(item.key))
  }, [favoriteKeys, pluginNavItems])

  const trackResourceSetup = useCallback(async (jobId) => {
    try {
      while (true) {
        await new Promise((resolve) => window.setTimeout(resolve, RESOURCE_SETUP_POLL_INTERVAL_MS))
        const status = await api(`/api/runtime/setup/${jobId}`)
        setResourceSetup(status)
        if (['succeeded', 'failed', 'missing'].includes(status.status)) {
          await loadDashboard()
          return status
        }
      }
    } catch (error) {
      const failed = { id: jobId, status: 'failed', step: '连接中断', message: '无法读取配置进度。', progress: 0, error: error.message }
      setResourceSetup(failed)
      notify(`一键配置失败：${error.message}`)
      return failed
    }
  }, [loadDashboard, notify])

  const startResourceSetup = useCallback(async (selectedKinds = ['nonebot']) => {
    if (resourceSetup?.status === 'running') return
    const kinds = selectedKinds === 'all'
      ? ['nonebot', 'astrbot', 'napcat']
      : Array.isArray(selectedKinds) ? selectedKinds : [selectedKinds]
    const requestedKinds = [...new Set(kinds)]
    try {
      const job = await api('/api/runtime/setup', { method: 'POST', body: JSON.stringify({ kinds: requestedKinds }) })
      if (!Array.isArray(job.kinds) || !requestedKinds.every((kind) => job.kinds.includes(kind))) {
        const failed = { ...job, status: 'failed', kinds: requestedKinds, step: '配置范围不可用', message: '管理服务未加载新的配置流程，请重启管理后端。', error: '后端版本过旧' }
        setResourceSetup(failed)
        notify('管理服务版本未更新，请重启管理后端后再试')
        return
      }
      setResourceSetup(job)
      if (job.id && job.status === 'running') {
        const result = await trackResourceSetup(job.id)
        if (result.status === 'succeeded') {
          notify(String(result.message || '').includes('缺少 QQ.exe')
            ? '配置完成，但当前缺少 QQ.exe，安装 QQ 后才能启动 Bot'
            : '一键配置完成，可以启动 Bot 了')
        }
      }
    } catch (error) {
      notify(`一键配置失败：${error.message}`)
    }
  }, [notify, resourceSetup?.status, trackResourceSetup])

  const navigate = useCallback((nextPage) => {
    setActive((currentPage) => {
      if (SECONDARY_PAGE_NAMES.has(nextPage) && nextPage !== currentPage) returnPageRef.current = currentPage
      return nextPage
    })
  }, [])

  const openOfficialQQBotWebUi = () => {
    setWebUiMenuOpen(false)
    if (embeddedWebUi?.kind !== 'official-qqbot') setOfficialWebUiSection('overview')
    setEmbeddedWebUi({ kind: 'official-qqbot', title: OFFICIAL_QQBOT_WEBUI_TITLE })
    setEmbeddedWebUiMinimized(false)
  }

  const navigateFavorite = useCallback((key) => {
    const favoriteFramework = getPluginFrameworkByFavoriteKey(key)
    if (favoriteFramework) {
      setPluginFramework(favoriteFramework)
      navigate('插件管理')
      return
    }
    navigate(key)
  }, [navigate])

  const returnToPreviousPage = useCallback(() => {
    setActive(returnPageRef.current || 'QQ 账号')
  }, [])

  const openPluginPage = useCallback((pluginId) => {
    const plugin = consolePlugins.find((item) => item.id === pluginId)
    if (plugin?.nav?.key) navigate(plugin.nav.key)
  }, [consolePlugins, navigate])

  const isAccountPage = active === 'QQ 账号'
  const showEmbeddedWebUi = Boolean(embeddedWebUi && !embeddedWebUiMinimized)
  const closeEmbeddedWebUi = () => {
    setEmbeddedWebUi(null)
    setEmbeddedWebUiMinimized(false)
  }
  const activePluginNav = pluginNavItems.find((item) => item.key === active)
  const isPluginPage = Boolean(activePluginNav)
  const pluginWebUiItems = getPluginWebUiItems({ api, notify, openExternal })
  // 插件注册后 pluginVersion 变化会触发重渲染，直接读取全局注册表即可拿到最新组件。
  const pluginPageComponent = getPluginPageComponent(active)

  return <div className="app-shell">
    {webUiLaunching && <div className="webui-launch-backdrop" role="status" aria-live="polite"><div className="webui-launch-dialog"><div className="webui-launch-icon"><Loader2 size={22} className="spin" /></div><div><strong>正在启动 {webUiLaunching}</strong><span>正在准备本机 WebUI，首次启动可能需要一点时间</span></div></div></div>}
     <header className="app-topbar">
      <div className="topbar-brand-wrap" ref={webUiMenuRef}><button type="button" className={`topbar-brand ${webUiMenuOpen ? 'open' : ''}`} onClick={() => setWebUiMenuOpen(value => !value)} aria-haspopup="menu" aria-expanded={webUiMenuOpen}><span>QQ 控制台</span><ChevronDown size={14} /></button>{webUiMenuOpen && <div className="webui-switcher" role="menu"><div className="webui-switcher-heading">切换 WebUI{selectedBot && <small>{selectedBot.name}</small>}</div>{selectedBot ? <><WebUiMenuItem icon={Server} label="NapCat WebUI" port={selectedBot.napcat_port || 6099} onClick={() => openWebUi('napcat')} /><WebUiMenuItem icon={Bot} label="AstrBot WebUI" port={astrbotDashboardPort(selectedBot.napcat_port || 6099)} disabled={selectedBot.framework !== 'astrbot'} disabledText="当前账号未使用 AstrBot" onClick={() => openWebUi('astrbot')} /></> : <div className="webui-switcher-empty">请先创建或选择一个 QQ 账号</div>}<WebUiMenuItem icon={Cable} label="FLLBot WebUI" port={fllbotWebUi?.port || 6701} disabled={Boolean(fllbotWebUi && !fllbotWebUi.available)} disabledText={fllbotWebUi?.reason || 'FLLBot 未配置'} onClick={openFllbotWebUi} /><WebUiMenuItem icon={ShieldCheck} label={OFFICIAL_QQBOT_WEBUI_TITLE} description="连接与消息插件" onClick={openOfficialQQBotWebUi} />{pluginWebUiItems.map((item) => <WebUiMenuItem key={item.id} icon={item.icon} label={item.label} port={item.port} disabled={item.disabled || Boolean(webUiLaunching)} disabledText={webUiLaunching ? '正在启动 WebUI…' : item.disabledText} onClick={() => launchPluginWebUi(item)} />)}</div>}</div>
      <div className="topbar-actions"><button className={`topbar-action ${unreadNotificationCount ? 'has-unread' : ''}`} onClick={openNotificationCenter} aria-label={unreadNotificationCount ? `通知，有${unreadNotificationCount}条未读` : '通知'} data-tooltip={unreadNotificationCount ? `${unreadNotificationCount} 条未读通知` : '通知'}><Bell size={16} />{unreadNotificationCount > 0 && <i className="notification-dot" aria-hidden="true" />}</button><span className={`service-pill ${online ? 'online' : ''}`}><i />{online ? '本机服务正常' : '等待连接'}</span><WindowControls /></div>
    </header>

    <div className={`app-body ${active === '系统设置' ? 'settings-mode' : ''} ${showEmbeddedWebUi ? 'webui-embedded-mode' : ''}`}>
      {showEmbeddedWebUi ? (
        embeddedWebUi.kind === 'official-qqbot'
          ? <OfficialQQBotWebUi onClose={closeEmbeddedWebUi} onMinimize={() => setEmbeddedWebUiMinimized(true)}
              section={officialWebUiSection} onSectionChange={setOfficialWebUiSection} />
          : <EmbeddedWebUiPage target={embeddedWebUi} onClose={closeEmbeddedWebUi} onMinimize={() => setEmbeddedWebUiMinimized(true)} />
      ) : <>
      <aside className="sidebar">
        <nav className="sidebar-nav">
          <NavItem icon={LayoutDashboard} label="概览" active={active} onClick={navigate} favoriteKey="page:概览" favorite={isFavorite('page:概览')} onToggleFavorite={toggleFavorite} />
          <NavItem icon={Puzzle} label="插件管理" active={active} onClick={navigate} favoriteKey="page:插件管理" favorite={isFavorite('page:插件管理')} onToggleFavorite={toggleFavorite} />
          <NavItem icon={UserRound} label="QQ 账号" active={active} onClick={navigate} favoriteKey="page:QQ 账号" favorite={isFavorite('page:QQ 账号')} onToggleFavorite={toggleFavorite} />
          <NavItem icon={Activity} label="运行状态" active={active} onClick={navigate} favoriteKey="page:运行状态" favorite={isFavorite('page:运行状态')} onToggleFavorite={toggleFavorite} />
          <div className="nav-section-label">收藏</div>
          {favoriteBots.length || favoritePages.length ? <>
            {favoriteBots.map((bot) => <NavItem key={bot.id} icon={Bot} label={bot.name} active={active === 'QQ 账号' && selectedBot?.id === bot.id} onClick={() => { navigate('QQ 账号'); setSelectedBotId(bot.id) }} favoriteKey={`bot:${bot.id}`} favorite onToggleFavorite={toggleFavorite} />)}
            {favoritePages.map(({ key, label, icon: Icon }) => <NavItem key={key} icon={Icon} label={label} active={getPluginFrameworkByFavoriteKey(key) ? active === '插件管理' && pluginFramework === getPluginFrameworkByFavoriteKey(key) : active} onClick={() => navigateFavorite(key)} favoriteKey={key} favorite onToggleFavorite={toggleFavorite} />)}
          </> : <div className="nav-empty">点击菜单右侧的星标添加快捷入口</div>}
          <div className="nav-section-label">服务</div>
          <NavItem icon={Server} label="NapCat" active={active} onClick={navigate} favoriteKey="page:NapCat" favorite={isFavorite('page:NapCat')} onToggleFavorite={toggleFavorite} />
          <NavItem icon={SquareTerminal} label="NoneBot" active={active} onClick={navigate} favoriteKey="page:NoneBot" favorite={isFavorite('page:NoneBot')} onToggleFavorite={toggleFavorite} />
          <NavItem icon={Bot} label="AstrBot" active={active} onClick={navigate} favoriteKey="page:AstrBot" favorite={isFavorite('page:AstrBot')} onToggleFavorite={toggleFavorite} />
          <NavItem icon={Cable} label="FLLBot" active={active} onClick={navigate} favoriteKey="page:FLLBot" favorite={isFavorite('page:FLLBot')} onToggleFavorite={toggleFavorite} />
          <NavItem icon={ShieldCheck} label={OFFICIAL_QQBOT_PAGE} active={active} onClick={navigate} favoriteKey={`page:${OFFICIAL_QQBOT_PAGE}`} favorite={isFavorite(`page:${OFFICIAL_QQBOT_PAGE}`)} onToggleFavorite={toggleFavorite} />
        </nav>
        <div className="sidebar-bottom" ref={moreMenuRef}>
          <div className="sidebar-bottom-actions">
            {moreMenuOpen && (
              <div className="more-menu">
                <button className="more-menu-item" onClick={() => { setMoreMenuOpen(false); navigate('系统设置') }}><Settings size={16} />设置</button>
                <button className="more-menu-item" onClick={() => { setMoreMenuOpen(false); setHelpOpen(true) }}><CircleHelp size={16} />帮助</button>
              </div>
            )}
            <button className="bottom-item" onClick={() => setMoreMenuOpen(value => !value)}><Ellipsis size={16} />更多</button>
          </div>
        </div>
      </aside>

      <main className={`main-content ${active === '运行状态' ? 'runtime-mode' : ''}`}>
        {active === '系统设置' ? <SettingsPage theme={theme} themePackage={themePackage} font={font} preferences={preferences} online={online} onThemeChange={setTheme} onThemePackageChange={setThemePackage} onFontChange={setFont} onPreferenceChange={updatePreference} onBack={returnToPreviousPage} onNavigate={navigate} onRefresh={refresh} onNotice={notify} /> : active === '概览' ? <OverviewPage bots={bots} stats={stats} napcat={napcat} online={online} logs={logs} refreshing={refreshing} refresh={refresh} onNavigate={navigate} onSelectBot={(botId) => { setSelectedBotId(botId); navigate('QQ 账号') }} /> : active === '运行状态' ? <RuntimeStatusPage bots={bots} system={system} stats={stats} napcat={napcat} online={online} refreshing={refreshing} refresh={refresh} busy={busy} action={action} onSelectBot={(botId) => { setSelectedBotId(botId); navigate('QQ 账号') }} /> : active === '插件管理' ? <PluginPage framework={pluginFramework} onFrameworkChange={setPluginFramework} frameworks={pluginFrameworks} consolePlugins={consolePlugins} refreshing={refreshing} onRefresh={refresh} busy={busy} onToggle={togglePlugin} onToggleConsolePlugin={toggleConsolePlugin} onInstallConsolePlugin={installConsolePluginFromGit} onOpenPluginPage={openPluginPage} onOpenFllbotWebUi={openFllbotWebUi} onNavigate={navigate} favorites={{ nonebot: isFavorite(PLUGIN_FRAMEWORK_FAVORITE_KEYS.nonebot), astrbot: isFavorite(PLUGIN_FRAMEWORK_FAVORITE_KEYS.astrbot), console: isFavorite(PLUGIN_FRAMEWORK_FAVORITE_KEYS.console), fllbot: isFavorite(PLUGIN_FRAMEWORK_FAVORITE_KEYS.fllbot) }} onToggleFavorite={toggleFavorite} /> : active === OFFICIAL_QQBOT_PAGE ? <OfficialQQBotPage onBack={returnToPreviousPage} onOpen={openOfficialQQBotWebUi} /> : RESOURCE_PAGE_KINDS[active] ? <ResourcePage key={active} kind={RESOURCE_PAGE_KINDS[active]} resource={resources?.[RESOURCE_PAGE_KINDS[active]]} officialUrl={OFFICIAL_RESOURCE_URLS[RESOURCE_PAGE_KINDS[active]]} setup={resourceSetup} onOpenSetup={() => setResourceSetupOpen(true)} onSelect={selectResource} onOpenPlugins={() => { setPluginFramework('fllbot'); navigate('插件管理') }} onRefresh={() => loadDashboard(true)} onBack={returnToPreviousPage} /> : isAccountPage ? <AccountWorkspace bots={bots} selectedBot={selectedBot} selectedBotId={selectedBotId} setSelectedBotId={setSelectedBotId} napcat={napcat} online={online} refreshing={refreshing} refresh={refresh} busy={busy} action={action} onSelectBot={(botId) => { setSelectedBotId(botId); navigate('QQ 账号') }} onCreate={() => setCreateOpen(true)} onDelete={() => setDeleteTarget(selectedBot)} logs={logs} logsPaused={logsPaused} onTogglePause={() => { setLogsPaused(value => !value); notify(logsPaused ? '日志同步已恢复' : '日志同步已暂停') }} onClear={clearLogs} onCommand={sendCommand} onSavePassword={savePassword} onSavePort={savePort} onSaveNapcatPort={saveNapcatPort} onSaveFramework={saveFramework} onOpenWebUi={openWebUi} onNotice={notify} /> : isPluginPage ? <PluginPageShell component={pluginPageComponent} label={activePluginNav?.label} theme={theme} themePackage={themePackage} font={font} online={online} bots={bots} stats={stats} napcat={napcat} resources={resources} active={active} navigate={navigate} notify={notify} api={api} refresh={refresh} /> : <PlaceholderPage active={active} onBack={() => navigate('QQ 账号')} />}
      </main>
      </>}
    </div>

    {embeddedWebUi && embeddedWebUiMinimized && <EmbeddedWebUiBubble target={embeddedWebUi} onOpen={() => setEmbeddedWebUiMinimized(false)} />}
     {notificationOpen && <NotificationCenterModal items={notificationState.items.filter(isNotificationActive)} onClose={() => setNotificationOpen(false)} />}
    {createOpen && <CreateAccountModal account={newAccount} creating={creating} onChange={setNewAccount} onClose={closeCreateModal} onSubmit={createAccount} />}
    {deleteTarget && <DeleteAccountModal bot={deleteTarget} deleting={deleting} onClose={() => !deleting && setDeleteTarget(null)} onConfirm={deleteAccount} />}
    {helpOpen && <HelpModal onClose={() => setHelpOpen(false)} />}
    {resources && resourceSetupOpen && <ResourceSetupModal key={resourceSetup?.id || 'new'} resources={resources} setup={resourceSetup} onSetup={startResourceSetup} onSelect={selectResource} onRefresh={() => loadDashboard(true)} onClose={() => setResourceSetupOpen(false)} />}
    {toast && <div className="toast"><span className="live-dot" />{toast}</div>}
  </div>
}
