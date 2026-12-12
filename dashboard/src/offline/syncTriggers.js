/**
 * syncTriggers.js — WHEN the outbox tries to upload (Concept 3).
 *
 *   1. app open              (start() runs one flush straight away)
 *   2. back online           (the browser's 'online' event)
 *   3. every 60 seconds      (catches a network that came back quietly)
 *   4. app brought to front  (visibilitychange -> visible)
 *   5. Background Sync       (the service worker's 'sync' event; on Android
 *                             Chrome this fires even after the tab was closed,
 *                             then the next open finishes the job. iPhone
 *                             Safari has no Background Sync, so 1-4 cover it.)
 */
export const PERIOD_MS = 60_000
export const SYNC_TAG = 'physiotrack-outbox'

export function startSyncTriggers(run, { periodMs = PERIOD_MS, target = globalThis } = {}) {
  let stopped = false
  const go = (why) => { if (!stopped) Promise.resolve(run(why)).catch(() => {}) }

  const onOnline = () => go('online')
  const onVisible = () => { if (target.document?.visibilityState === 'visible') go('visible') }
  const onSwMessage = (ev) => { if (ev?.data?.type === 'sync-outbox') go('background-sync') }

  target.addEventListener?.('online', onOnline)
  target.document?.addEventListener?.('visibilitychange', onVisible)
  target.navigator?.serviceWorker?.addEventListener?.('message', onSwMessage)
  const timer = setInterval(() => go('timer'), periodMs)
  go('app-open')

  return () => {
    stopped = true
    clearInterval(timer)
    target.removeEventListener?.('online', onOnline)
    target.document?.removeEventListener?.('visibilitychange', onVisible)
    target.navigator?.serviceWorker?.removeEventListener?.('message', onSwMessage)
  }
}

/** Ask the service worker to wake us when the network is back (where supported). */
export async function requestBackgroundSync() {
  try {
    const reg = await navigator.serviceWorker?.ready
    if (reg?.sync?.register) {
      await reg.sync.register(SYNC_TAG)
      return true
    }
  } catch { /* not supported or denied: the other triggers still work */ }
  return false
}
