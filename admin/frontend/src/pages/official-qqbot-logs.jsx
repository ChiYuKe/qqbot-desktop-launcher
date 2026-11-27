import { useLayoutEffect, useRef, useState } from 'react'
import { Pause, Play, Search } from 'lucide-react'
import { SettingsSelect } from '../settings/controls.jsx'

const levels = { INFO: '信息', WARN: '警告', ERROR: '错误' }
const levelOptions = [
  { value: '', label: '全部级别' },
  ...Object.entries(levels).map(([value, label]) => ({ value, label })),
]

function ChatDetails({ chat }) {
  return <div className="official-qqbot-log-chat">
    <div className="official-qqbot-log-chat-meta">
      {chat.scope === 'group' && <span title={chat.group_openid}>群聊 <strong>{chat.group_name || chat.group_openid || '未知群'}</strong></span>}
      <span title={chat.sender_openid}>发送者 <strong>{chat.sender_name || chat.sender_openid || '未知发送者'}</strong></span>
    </div>
    {chat.content && <div className="official-qqbot-log-chat-body">{chat.content}</div>}
    {chat.attachment_count > 0 && <div className="official-qqbot-log-chat-attachment">{chat.attachment_count} 个附件</div>}
    {!chat.content && !chat.attachment_count && <div className="official-qqbot-log-chat-attachment">无文本正文</div>}
  </div>
}

export function OfficialQQBotLogs({ data, error }) {
  const [query, setQuery] = useState('')
  const [level, setLevel] = useState('')
  const [following, setFollowing] = useState(true)
  const feed = useRef(null)
  const logs = data?.logs ?? (data?.events ?? []).map((event, index) => ({
    id: `${event.time}-${index}`, time: event.time, level: 'INFO', source: '网关',
    message: '收到 QQ 网关事件', event_type: event.type,
  })).reverse()
  const term = query.trim().toLowerCase()
  const visibleLogs = logs.filter(log =>
    (!level || log.level === level) &&
    (!term || [
      log.message, log.source, log.event_type, log.chat?.group_name, log.chat?.group_openid,
      log.chat?.sender_name, log.chat?.sender_openid, log.chat?.content,
    ].some(value => value?.toLowerCase().includes(term))),
  )
  const latestId = visibleLogs.at(-1)?.id

  useLayoutEffect(() => {
    if (following && feed.current) feed.current.scrollTop = feed.current.scrollHeight
  }, [following, latestId])

  function handleScroll(event) {
    const { scrollTop, scrollHeight, clientHeight } = event.currentTarget
    if (following && scrollHeight - scrollTop - clientHeight > 24) setFollowing(false)
  }

  return <section className="official-qqbot-log-panel" aria-label="官方 QQBot 日志">
    <div className="official-qqbot-log-toolbar">
      <label className="official-qqbot-log-search"><Search size={15} />
        <input type="search" aria-label="搜索日志" placeholder="搜索事件、群聊、发送者或正文"
          value={query} onChange={event => setQuery(event.target.value)} />
      </label>
      <SettingsSelect ariaLabel="日志级别" value={level} onChange={setLevel} options={levelOptions} />
      <button type="button" className="secondary" onClick={() => setFollowing(value => !value)}>
        {following ? <Pause size={15} /> : <Play size={15} />}{following ? '暂停滚动' : '跟随最新'}
      </button>
    </div>
    {error && <div className="official-qqbot-log-feedback" role="status">日志同步失败，正在等待管理服务恢复。</div>}
    <div className="official-qqbot-log-feed" ref={feed} onScroll={handleScroll} tabIndex={0} aria-label="日志记录">
      {visibleLogs.length ? <ol>
        {visibleLogs.map(log => <li key={log.id}>
          <time dateTime={log.time}>{new Date(log.time).toLocaleTimeString(undefined, { hour12: false })}</time>
          <span className="official-qqbot-log-level" data-level={log.level}>{levels[log.level] ?? log.level}</span>
          <span className="official-qqbot-log-source">{log.source}</span>
          <div className="official-qqbot-log-message">
            {log.message}{log.event_type && <code>{log.event_type}</code>}
            {log.chat && <ChatDetails chat={log.chat} />}
          </div>
        </li>)}
      </ol> : <p className="official-qqbot-log-empty">{!data ? (error ? '暂时无法读取日志' : '正在读取日志') : logs.length ? '没有匹配的日志' : '暂无日志'}</p>}
    </div>
    <footer className="official-qqbot-log-footer">
      <span>显示 {visibleLogs.length} / {logs.length} 条</span>
      <span>{error ? '等待同步' : following ? '跟随最新' : '滚动已暂停'}</span>
    </footer>
  </section>
}
