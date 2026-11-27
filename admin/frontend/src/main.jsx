// Browser entry: load styles, expose the plugin runtime and mount the app.
import React from 'react'
import { createRoot } from 'react-dom/client'
import { App } from './app/App.jsx'
import { AppErrorBoundary } from './app/AppErrorBoundary.jsx'
import './styles.css'
import './layout.css'
import './theme-packages/blue.css'

window.React = React

window.addEventListener('error', (event) => {
  console.error('[QQ 控制台] 未捕获前端异常', event.error || event.message)
})
window.addEventListener('unhandledrejection', (event) => {
  console.error('[QQ 控制台] 未处理 Promise 异常', event.reason)
})

createRoot(document.getElementById('root')).render(<AppErrorBoundary><App /></AppErrorBoundary>)
