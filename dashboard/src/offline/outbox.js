/**
 * outbox.js — work that must reach the server, kept on the device until it does.
 *
 * The rules (Concept 3), the same as the laptop's session_packager.py:
 *   2xx                  -> delete from the outbox (only now: never before the server confirms)
 *   500+, timeout, no net-> keep; retry with back-off 2 s, 4 s, 8 s ... 60 s
 *   429                  -> keep; wait as long as the server's Retry-After says
 *   401                  -> keep; stop this flush, the user must log in again
 *   other 4xx (400, 404, 409, 410, 413, 422 ...)
 *                        -> retrying cannot help: move to the rejected list
 *                           (kept, shown, exportable) instead of retrying forever
 *
 * An item = { owner, kind, payload, createdAt, attempts, nextAttemptAt, lastError }
 * `kind` picks the sender function that knows how to upload it.
 */
import { db } from './db'

export const MAX_DELAY_MS = 60_000
const BASE_DELAY_MS = 2_000

export function backoffMs(attempts) {
  return Math.min(MAX_DELAY_MS, BASE_DELAY_MS * 2 ** Math.max(0, attempts - 1))
}

export function classify(err) {
  const status = err?.response?.status
  if (status == null) return 'retry'                 // no answer: offline, DNS, timeout
  if (status === 401) return 'auth'
  if (status === 429) return 'retry'
  if (status === 408) return 'retry'
  if (status >= 500) return 'retry'
  if (status >= 400) return 'reject'
  return 'retry'
}

export async function enqueue(owner, kind, payload, now = Date.now()) {
  return db().outbox.add({ owner, kind, payload, createdAt: now, attempts: 0, nextAttemptAt: now, lastError: null })
}

export async function pending(owner) {
  return db().outbox.where('owner').equals(owner).sortBy('createdAt')
}

export async function rejectedItems(owner) {
  return db().rejected.where('owner').equals(owner).toArray()
}

let flushing = null

/**
 * Try to send every due item for `owner`. senders = { kind: async (payload) => any }.
 * Returns { sent, retry, rejected, auth } counts. One flush at a time.
 */
export function flush(owner, senders, { now = () => Date.now(), force = false } = {}) {
  if (flushing) return flushing
  flushing = (async () => {
    const result = { sent: 0, retry: 0, rejected: 0, auth: false }
    try {
      const items = await pending(owner)
      for (const item of items) {
        if (!force && item.nextAttemptAt > now()) { result.retry += 1; continue }
        const send = senders[item.kind]
        if (!send) { result.retry += 1; continue }
        try {
          await send(item.payload)
          await db().outbox.delete(item.id)                       // confirmed: now it may go
          result.sent += 1
        } catch (err) {
          const verdict = classify(err)
          const message = err?.response?.data?.detail || err?.message || 'error'
          if (verdict === 'auth') {
            await db().outbox.update(item.id, { lastError: 'login needed' })
            result.auth = true
            break                                                  // every item would fail the same way
          }
          if (verdict === 'reject') {
            await db().transaction('rw', db().outbox, db().rejected, async () => {
              await db().rejected.add({ ...item, id: undefined, rejectedAt: now(),
                status: err.response.status, reason: String(message).slice(0, 300) })
              await db().outbox.delete(item.id)
            })
            result.rejected += 1
            continue
          }
          const attempts = item.attempts + 1
          let wait = backoffMs(attempts)
          const retryAfter = Number(err?.response?.headers?.['retry-after'])
          if (Number.isFinite(retryAfter) && retryAfter > 0) wait = Math.max(wait, retryAfter * 1000)
          await db().outbox.update(item.id, { attempts, nextAttemptAt: now() + wait, lastError: String(message).slice(0, 300) })
          result.retry += 1
        }
      }
    } finally {
      flushing = null
    }
    return result
  })()
  return flushing
}

/** Everything still on this device for `owner`, as one JSON file (export fallback). */
export async function exportAll(owner) {
  const [outbox, rejected, cache] = await Promise.all([
    pending(owner),
    rejectedItems(owner),
    db().cache.where('owner').equals(owner).toArray(),
  ])
  return {
    format: 'physiotrack-device-export.v1',
    exportedAt: new Date().toISOString(),
    owner,
    note: 'Items in "outbox" have NOT reached the server yet. Send this file to your physiotherapist if uploading keeps failing.',
    outbox,
    rejected,
    cache,
  }
}

export function downloadJson(doc, filename) {
  const blob = new Blob([JSON.stringify(doc, null, 2)], { type: 'application/json' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}
