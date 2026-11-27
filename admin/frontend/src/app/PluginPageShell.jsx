import { ChevronLeft, Puzzle } from 'lucide-react'

// 插件页面外壳：为插件提供的页面组件包裹统一的标题栏，并在组件尚未注册时给出加载提示。
export function PluginPageShell({ component: Component, label, navigate: nav, ...props }) {
  return <section className="plugin-page">
    <header className="plugin-page-header">
      <div>
        <div className="eyebrow">控制台插件</div>
        <h1>{label || '插件页面'}</h1>
      </div>
      <button type="button" className="plain-icon plugin-page-back" data-tooltip="返回插件管理" onClick={() => nav?.('插件管理')} aria-label="返回插件管理">
        <ChevronLeft size={17} />
      </button>
    </header>
    {typeof Component === 'function'
      ? <Component {...props} />
      : <div className="plugin-empty"><Puzzle size={22} /><strong>插件页面加载中</strong><span>插件脚本加载完成后会自动显示，或刷新页面重试。</span></div>}
  </section>
}
