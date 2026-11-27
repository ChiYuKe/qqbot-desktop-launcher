import { afterEach, describe, expect, it, vi } from 'vitest'
import { getPluginError, getPluginPageComponent, getPluginWebUiItems, initPluginHost, loadPluginScript, unloadPlugin } from './console-plugins.js'

afterEach(() => {
  for (const id of ['test-plugin', 'other-plugin']) unloadPlugin(id)
  vi.restoreAllMocks()
})

describe('console plugin lifecycle', () => {
  it('deduplicates in-flight scripts and permits retry after network failure', () => {
    loadPluginScript('test-plugin', 'frontend.js')
    loadPluginScript('test-plugin', 'frontend.js')
    const scripts = document.querySelectorAll('script[data-plugin-id="test-plugin"]')
    expect(scripts).toHaveLength(1)
    scripts[0].dispatchEvent(new Event('error'))
    expect(getPluginError('test-plugin')).toContain('加载失败')
    loadPluginScript('test-plugin', 'frontend.js')
    expect(document.querySelectorAll('script[data-plugin-id="test-plugin"]')).toHaveLength(1)
  })

  it('cleans registered UI, styles and hooks when disabled', () => {
    initPluginHost([])
    expect(window.__QQBOT_PLUGINS__).toBe(window.__DSH_PLUGINS__)
    const dispose = vi.fn()
    const Page = () => null
    window.__QQBOT_PLUGINS__.register({ id: 'test-plugin', pages: { 'page:test-plugin': Page }, dispose })
    window.__QQBOT_PLUGINS__.addStyle('test-plugin', 'style.css')
    expect(getPluginPageComponent('page:test-plugin')).toBe(Page)
    initPluginHost([{ id: 'test-plugin', enabled: false }])
    expect(dispose).toHaveBeenCalledOnce()
    expect(getPluginPageComponent('page:test-plugin')).toBeNull()
    expect(document.querySelector('link[data-plugin-id="test-plugin"]')).toBeNull()
  })

  it('supports partial initialization without unloading unrelated plugins', () => {
    initPluginHost([])
    const Page = () => null
    window.__QQBOT_PLUGINS__.register({ id: 'other-plugin', pages: { 'page:other-plugin': Page } })
    initPluginHost([{ id: 'test-plugin', enabled: true }])
    expect(getPluginPageComponent('page:other-plugin')).toBe(Page)
  })

  it('deduplicates menu registrations and reports unregistered entrypoints', () => {
    initPluginHost([])
    const registration = { id: 'test-plugin', webuiItems: [{ id: 'menu', label: 'Test', onClick: vi.fn() }] }
    window.__QQBOT_PLUGINS__.register(registration)
    window.__QQBOT_PLUGINS__.register(registration)
    expect(getPluginWebUiItems()).toHaveLength(1)
    loadPluginScript('other-plugin', 'frontend.js')
    document.querySelector('script[data-plugin-id="other-plugin"]').dispatchEvent(new Event('load'))
    expect(getPluginError('other-plugin')).toContain('未正确注册')
  })
})
