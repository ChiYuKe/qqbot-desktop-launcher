import { useCallback, useEffect, useRef, useState } from 'react'
import {
  NOTIFICATION_FEED_URL, NOTIFICATION_MAX_ITEMS, NOTIFICATION_POLL_INTERVAL_MS,
  NOTIFICATION_STORAGE_KEY, isNotificationActive, normalizeNotification, readNotificationState,
} from '../constants.js'

export function useNotifications(enabled) {
  const [notificationState, setNotificationState] = useState(readNotificationState)
  const notificationStateRef = useRef(notificationState)

  useEffect(() => {
    notificationStateRef.current = notificationState
    try {
      window.localStorage.setItem(NOTIFICATION_STORAGE_KEY, JSON.stringify(notificationState))
    } catch {
      // Notification history is optional; a full local storage must not break the console.
    }
  }, [notificationState])

  useEffect(() => {
    let disposed = false
    let timer = null
    let inFlight = false

    if (!enabled) return undefined

    const syncNotifications = async () => {
      if (disposed || inFlight) return
      inFlight = true
      try {
        const current = notificationStateRef.current
        const endpoint = new URL(NOTIFICATION_FEED_URL)
        // Keep the one-minute polling interval from serving a stale branch file
        // from an intermediate cache while preserving normal CDN caching.
        endpoint.searchParams.set('v', String(Math.floor(Date.now() / NOTIFICATION_POLL_INTERVAL_MS)))
        const response = await fetch(endpoint, { headers: { Accept: 'application/json' } })
        if (response.ok) {
          const payload = await response.json()
          const remoteItems = Array.isArray(payload) ? payload : payload?.items
          const incoming = Array.isArray(remoteItems)
            ? remoteItems.map(normalizeNotification).filter(Boolean).filter(isNotificationActive)
            : []
          const nextCursor = String(payload?.cursor || current.cursor)
          // GitHub exposes a complete snapshot rather than an append-only
          // cursor. Treat the remote file as authoritative so deleted notices
          // disappear locally, while the local read flag survives polling.
          const remoteById = new Map()
          incoming.forEach((item) => remoteById.set(item.id, item))
          const remoteSnapshot = [...remoteById.values()].sort((left, right) => {
            const leftTime = Date.parse(left.created_at)
            const rightTime = Date.parse(right.created_at)
            if (Number.isFinite(leftTime) && Number.isFinite(rightTime) && leftTime !== rightTime) return rightTime - leftTime
            return 0
          })
          const cachedById = new Map(current.items.map((item) => [item.id, item]))
          const nextState = {
            version: 1,
            initialized: true,
            cursor: nextCursor,
            items: remoteSnapshot.map((item) => ({
              ...item,
              read: current.initialized ? Boolean(cachedById.get(item.id)?.read) : true,
            })).slice(0, NOTIFICATION_MAX_ITEMS),
          }
          if (current.initialized) {
            const newItems = remoteSnapshot.filter((item) => !cachedById.has(item.id))
            newItems.forEach((item) => {
              const nextItem = nextState.items.find((candidate) => candidate.id === item.id)
              if (nextItem) nextItem.read = false
            })
          }
          notificationStateRef.current = nextState
          setNotificationState(nextState)
        }
      } catch {
        // Remote notices are optional. Keep the last local snapshot on network errors.
      } finally {
        inFlight = false
        if (!disposed) timer = window.setTimeout(syncNotifications, NOTIFICATION_POLL_INTERVAL_MS)
      }
    }

    void syncNotifications()
    return () => {
      disposed = true
      if (timer) window.clearTimeout(timer)
    }
  }, [enabled])

  const markAllRead = useCallback(() => {
    setNotificationState((current) => {
      const next = { ...current, items: current.items.map((item) => ({ ...item, read: true })) }
      notificationStateRef.current = next
      return next
    })
  }, [])

  return { notificationState, markAllRead }
}
