import { useEffect, useState } from 'react'
import { CACHE_EVENT } from '../api'

/** Shows "Offline — showing data saved at …" whenever a page is served from the read cache. */
export default function OfflineBanner() {
  const [savedAt, setSavedAt] = useState(null)
  const [online, setOnline] = useState(globalThis.navigator?.onLine ?? true)

  useEffect(() => {
    const onCache = (e) => setSavedAt(e.detail?.fromCache ? e.detail.savedAt : null)
    const up = () => setOnline(true)
    const down = () => setOnline(false)
    globalThis.addEventListener(CACHE_EVENT, onCache)
    globalThis.addEventListener('online', up)
    globalThis.addEventListener('offline', down)
    return () => {
      globalThis.removeEventListener(CACHE_EVENT, onCache)
      globalThis.removeEventListener('online', up)
      globalThis.removeEventListener('offline', down)
    }
  }, [])

  if (!savedAt && online) return null
  return (
    <div role="status" className="border-b border-amber-300 bg-amber-50 px-6 py-2 text-sm text-amber-900">
      {savedAt
        ? <>You are offline. Showing data saved on this device at <b>{new Date(savedAt).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}</b>. Changes need the internet.</>
        : <>You are offline. Pages you opened before are still available.</>}
    </div>
  )
}
