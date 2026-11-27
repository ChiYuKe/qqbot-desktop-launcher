import { useCallback, useEffect, useState } from 'react'
import { DEFAULT_THEME_PACKAGE, getThemePackage, THEME_PACKAGES } from '../theme-packages/index.js'
import { FONT_OPTIONS, FONT_STORAGE_KEY, PREFERENCES_STORAGE_KEY, THEME_PACKAGE_STORAGE_KEY, readPreferences } from '../constants.js'

export function useAppearance() {
  const [theme, setTheme] = useState(() => window.localStorage.getItem('qq-console-theme') || 'system')
  const [themePackage, setThemePackage] = useState(() => {
    const saved = window.localStorage.getItem(THEME_PACKAGE_STORAGE_KEY)
    return THEME_PACKAGES.some((item) => item.id === saved) ? saved : DEFAULT_THEME_PACKAGE.id
  })
  const [font, setFont] = useState(() => {
    const saved = window.localStorage.getItem(FONT_STORAGE_KEY)
    return saved === 'harmony' || !FONT_OPTIONS.some((option) => option.value === saved) ? 'system' : saved
  })
  const [preferences, setPreferences] = useState(readPreferences)
  useEffect(() => {
    const media = window.matchMedia('(prefers-color-scheme: dark)')
    const applyTheme = () => {
      document.documentElement.dataset.theme = theme === 'system' ? (media.matches ? 'dark' : 'light') : theme
    }
    applyTheme()
    media.addEventListener?.('change', applyTheme)
    window.localStorage.setItem('qq-console-theme', theme)
    return () => media.removeEventListener?.('change', applyTheme)
  }, [theme])

  useEffect(() => {
    const selectedPackage = getThemePackage(themePackage)
    document.documentElement.dataset.themePackage = selectedPackage.id
    window.localStorage.setItem(THEME_PACKAGE_STORAGE_KEY, selectedPackage.id)
  }, [themePackage])

  useEffect(() => {
    const selectedFont = FONT_OPTIONS.find((option) => option.value === font) || FONT_OPTIONS[0]
    document.documentElement.dataset.font = selectedFont.value
    document.documentElement.style.setProperty('--app-font-family', selectedFont.family)
    window.localStorage.setItem(FONT_STORAGE_KEY, selectedFont.value)
  }, [font])

  useEffect(() => {
    document.documentElement.dataset.density = preferences.density
    document.documentElement.dataset.reducedMotion = preferences.reduceMotion ? 'true' : 'false'
    window.localStorage.setItem(PREFERENCES_STORAGE_KEY, JSON.stringify(preferences))
  }, [preferences])

  const updatePreference = useCallback((key, value) => {
    setPreferences((current) => ({ ...current, [key]: value }))
  }, [])

  return { theme, setTheme, themePackage, setThemePackage, font, setFont, preferences, updatePreference }
}
