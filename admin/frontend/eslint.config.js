import js from '@eslint/js'
import globals from 'globals'
import reactHooks from 'eslint-plugin-react-hooks'
import reactRefresh from 'eslint-plugin-react-refresh'

export default [
  { ignores: ['dist/**', 'node_modules/**', 'src/api/generated/**'] },
  {
    files: ['**/*.{js,jsx,ts,tsx}'],
    languageOptions: {
      ecmaVersion: 2022,
      globals: { ...globals.browser, ...globals.node },
      parserOptions: { ecmaFeatures: { jsx: true }, sourceType: 'module' },
    },
    plugins: {
      'react-hooks': reactHooks,
      'react-refresh': reactRefresh,
    },
    rules: {
      ...js.configs.recommended.rules,
      ...reactHooks.configs.recommended.rules,
      'no-unused-vars': ['error', { argsIgnorePattern: '^_', varsIgnorePattern: '^_' }],
      'react-refresh/only-export-components': ['warn', { allowConstantExport: true }],
      // The dashboard intentionally syncs local UI state with remote resource
      // changes and uses refs for live display anchors.
      'react-hooks/set-state-in-effect': 'warn',
      'react-hooks/purity': 'warn',
      'react-hooks/refs': 'warn',
    },
  },
  {
    files: ['src/lib/**/*.{js,jsx,ts,tsx}', 'src/hooks/**/*.{js,jsx,ts,tsx}', 'src/theme-packages/**/*.{js,jsx,ts,tsx}'],
    ignores: ['**/*.test.*'],
    rules: {
      'no-restricted-imports': ['error', { patterns: [{
        group: ['**/app/**', '**/pages/**', '**/settings/**', '**/main.jsx'],
        message: '基础工具、hooks 和主题不能反向依赖应用组装或页面；通过参数与返回值协作。',
      }] }],
    },
  },
  {
    files: ['src/pages/**/*.{js,jsx,ts,tsx}', 'src/settings/**/*.{js,jsx,ts,tsx}', 'src/components.jsx'],
    rules: {
      'no-restricted-imports': ['error', { patterns: [{
        group: ['**/app/**', '**/main.jsx'],
        message: '页面和组件不能反向依赖应用入口；通过 props 或独立 hook 传入能力。',
      }] }],
    },
  },
]
