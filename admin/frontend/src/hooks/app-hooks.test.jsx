import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useAppearance } from './useAppearance.js'
import { useNotifications } from './useNotifications.js'
import { NOTIFICATION_STORAGE_KEY } from '../constants.js'

let root
let element

async function mount(Component) {
  globalThis.IS_REACT_ACT_ENVIRONMENT = true
  element = document.createElement('div')
  document.body.appendChild(element)
  root = createRoot(element)
  await act(async () => root.render(<Component />))
}

afterEach(async () => {
  if (root) await act(async () => root.unmount())
  root = null
  element?.remove()
  window.localStorage.clear()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.useRealTimers()
})

describe('application hooks', () => {
  it('persists appearance changes and releases system theme subscriptions', async () => {
    const removeEventListener = vi.fn()
    vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener: vi.fn(), removeEventListener }))
    let appearance
    function Probe() {
      appearance = useAppearance()
      return null
    }
    await mount(Probe)
    expect(document.documentElement.dataset.theme).toBe('dark')
    await act(async () => appearance.setTheme('light'))
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(window.localStorage.getItem('qq-console-theme')).toBe('light')
    await act(async () => root.unmount())
    root = null
    expect(removeEventListener).toHaveBeenCalledWith('change', expect.any(Function))
  })

  it('does not fetch remote notices while notifications are disabled', async () => {
    const fetch = vi.fn()
    vi.stubGlobal('fetch', fetch)
    function Probe() { useNotifications(false); return null }
    await mount(Probe)
    expect(fetch).not.toHaveBeenCalled()
  })

  it('preserves read actions and stops polling after unmount', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ items: [] }) }))
    let notifications
    function Probe() { notifications = useNotifications(true); return null }
    await mount(Probe)
    expect(fetch).toHaveBeenCalledOnce()
    await act(async () => notifications.markAllRead())
    expect(JSON.parse(window.localStorage.getItem(NOTIFICATION_STORAGE_KEY)).initialized).toBe(true)
    await act(async () => root.unmount())
    root = null
    await act(async () => vi.advanceTimersByTime(120000))
    expect(fetch).toHaveBeenCalledOnce()
  })
})
