// Share the desktop's effective theme with its FLLBot frame, including theme packages.
// Only appearance values are sent; the payload contains no credentials or settings data.
const THEME_TOKENS = {
  '--desktop-canvas': '--canvas',
  '--desktop-panel': '--panel',
  '--desktop-field': '--surface-strong',
  '--desktop-selected': '--selected',
  '--desktop-ink': '--ink',
  '--desktop-muted': '--muted',
  '--desktop-subtle': '--subtle',
  '--desktop-line': '--line',
  '--desktop-line-strong': '--line-strong',
  '--desktop-accent': '--accent',
  '--desktop-accent-dark': '--accent-dark',
  '--desktop-green': '--green',
  '--desktop-red': '--red',
  '--desktop-yellow': '--yellow',
  '--desktop-shadow': '--panel-shadow',
  '--app-font-family': '--app-font-family',
  '--scrollbar-width': '--scrollbar-width',
  '--scrollbar-thumb': '--scrollbar-thumb',
  '--scrollbar-thumb-hover': '--scrollbar-thumb-hover',
  '--scrollbar-track': '--scrollbar-track',
}

export function readFllbotDesktopTheme(doc = document) {
  const root = doc.documentElement
  const style = doc.defaultView.getComputedStyle(root)
  const variables = {}
  for (const [target, source] of Object.entries(THEME_TOKENS)) {
    const value = style.getPropertyValue(source).trim()
    if (value) variables[target] = value
  }
  const sidebar = doc.querySelector('.sidebar')
  if (sidebar) variables['--desktop-sidebar'] = doc.defaultView.getComputedStyle(sidebar).backgroundColor
  return {
    type: 'fllbot:desktop-theme',
    theme: root.dataset.theme === 'dark' ? 'dark' : 'light',
    density: root.dataset.density === 'compact' ? 'compact' : 'comfortable',
    reducedMotion: root.dataset.reducedMotion === 'true',
    variables,
  }
}

export function sendFllbotDesktopTheme(frame, target) {
  if (target?.kind !== 'fllbot' || !frame?.contentWindow) return
  let origin
  try { origin = new URL(target.url).origin } catch { return }
  if (!/^https?:\/\//.test(origin)) return
  frame.contentWindow.postMessage(readFllbotDesktopTheme(), origin)
}
