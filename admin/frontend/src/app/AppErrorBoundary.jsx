import React from 'react'
import { copyText } from '../lib/api.js'

export class AppErrorBoundary extends React.Component {
  constructor(props) {
    super(props)
    this.state = { error: null, stack: '' }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error('[QQ 控制台] React 渲染异常', error, info.componentStack)
    const record = {
      at: new Date().toISOString(),
      message: error?.message || String(error),
      stack: String(info.componentStack || '').slice(0, 2000),
    }
    try {
      const history = JSON.parse(window.localStorage.getItem('qq-console-last-errors') || '[]')
      if (!Array.isArray(history)) throw new Error('bad history')
      history.push(record)
      window.localStorage.setItem('qq-console-last-errors', JSON.stringify(history.slice(-3)))
    } catch {
      try {
        window.localStorage.setItem('qq-console-last-errors', JSON.stringify([record]))
      } catch {
        // localStorage 不可用时只保留在内存中
      }
    }
    this.setState({ stack: record.stack })
  }

  render() {
    if (!this.state.error) return this.props.children
    const message = this.state.error?.message || String(this.state.error)
    return <main className="app-runtime-error" role="alert">
      <div className="app-runtime-error-card">
        <h1>控制台渲染异常</h1>
        <p>页面运行过程中遇到错误，管理服务仍可能在后台运行。</p>
        <code>{message}</code>
        {this.state.stack && <details className="app-runtime-error-stack"><summary>组件调用栈（排查用）</summary><pre>{this.state.stack}</pre></details>}
        <p className="app-runtime-error-hint">错误已保存在本机（qq-console-last-errors），下次出现时点「复制错误信息」发给开发者即可定位。</p>
        <div className="app-runtime-error-actions">
          <button type="button" onClick={() => copyText(`${message}\n\n${this.state.stack || ''}`).catch(() => {})}>复制错误信息</button>
          <button type="button" onClick={() => this.setState({ error: null, stack: '' })}>重试</button>
          <button type="button" onClick={() => window.location.reload()}>重新加载控制台</button>
        </div>
      </div>
    </main>
  }
}
