// 极简 Markdown 渲染：只支持插件 README 用到的子集（标题、列表、表格、代码块、
// 引用、粗体、行内代码、链接）。先整体转义再套标签，不接受原始 HTML，链接仅放行 http(s)。

const escapeHtml = (text) => String(text)
  .replace(/&/g, '&amp;')
  .replace(/</g, '&lt;')
  .replace(/>/g, '&gt;')
  .replace(/"/g, '&quot;')

function inline(text) {
  let value = escapeHtml(text)
  value = value.replace(/`([^`]+)`/g, (_, code) => `<code>${code}</code>`)
  value = value.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  value = value.replace(/(^|[^*])\*([^*]+)\*/g, '$1<em>$2</em>')
  value = value.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (match, label, href) => {
    if (!/^https?:\/\//i.test(href)) return match
    return `<a href="${href}" target="_blank" rel="noreferrer noopener">${label}</a>`
  })
  return value
}

const splitCells = (row) => row.replace(/^\|/, '').replace(/\|$/, '').split('|').map((cell) => cell.trim())

function renderTable(rows) {
  const header = splitCells(rows[0])
  const body = rows.slice(2).map(splitCells)
  const head = header.map((cell) => `<th>${inline(cell)}</th>`).join('')
  const lines = body.map((cells) => `<tr>${cells.map((cell) => `<td>${inline(cell)}</td>`).join('')}</tr>`).join('')
  return `<table><thead><tr>${head}</tr></thead><tbody>${lines}</tbody></table>`
}

export function renderMarkdown(source) {
  const text = String(source || '').replace(/\r\n?/g, '\n').trim()
  if (!text) return ''

  const blocks = []
  const stash = (html) => {
    blocks.push(html)
    return `@@FLLBOT_MD_${blocks.length - 1}@@`
  }

  let working = text.replace(/```[^\n]*\n([\s\S]*?)```/g, (_, code) => stash(`<pre><code>${escapeHtml(code.replace(/\n$/, ''))}</code></pre>`))
  working = working.replace(/(?:^\|.*\|[ \t]*\n?)+/gm, (block) => {
    const rows = block.trim().split('\n').map((row) => row.trim()).filter(Boolean)
    if (rows.length < 2 || !/^\|[\s:|-]+\|$/.test(rows[1])) return block
    return `${stash(renderTable(rows))}\n`
  })

  const out = []
  let list = ''
  let paragraph = []
  let quote = []

  const closeList = () => {
    if (list) {
      out.push(`</${list}>`)
      list = ''
    }
  }
  const flushParagraph = () => {
    if (paragraph.length) {
      out.push(`<p>${inline(paragraph.join(' '))}</p>`)
      paragraph = []
    }
  }
  const flushQuote = () => {
    if (quote.length) {
      out.push(`<blockquote>${inline(quote.join(' '))}</blockquote>`)
      quote = []
    }
  }
  const breakAll = () => {
    closeList()
    flushParagraph()
    flushQuote()
  }

  for (const raw of working.split('\n')) {
    const line = raw.trimEnd()
    const blockMatch = line.match(/^@@FLLBOT_MD_(\d+)@@$/)
    if (blockMatch) {
      breakAll()
      out.push(blocks[Number(blockMatch[1])])
      continue
    }
    if (!line.trim()) {
      breakAll()
      continue
    }

    const heading = line.match(/^(#{1,6})\s+(.*)$/)
    if (heading) {
      breakAll()
      const level = heading[1].length
      out.push(`<h${level}>${inline(heading[2])}</h${level}>`)
      continue
    }
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(line.trim())) {
      breakAll()
      out.push('<hr />')
      continue
    }
    if (line.startsWith('>')) {
      closeList()
      flushParagraph()
      quote.push(line.replace(/^>\s?/, ''))
      continue
    }

    const bullet = line.match(/^[-*+]\s+(.*)$/)
    const ordered = line.match(/^\d+[.)]\s+(.*)$/)
    if (bullet || ordered) {
      flushParagraph()
      flushQuote()
      const kind = bullet ? 'ul' : 'ol'
      if (list !== kind) {
        closeList()
        out.push(`<${kind}>`)
        list = kind
      }
      out.push(`<li>${inline((bullet || ordered)[1])}</li>`)
      continue
    }

    flushQuote()
    paragraph.push(line.trim())
  }
  breakAll()
  return out.join('\n')
}
