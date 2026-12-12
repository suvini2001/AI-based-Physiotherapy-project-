/**
 * readCache.js — keep a copy of what was read from the server, for offline use.
 *
 * cached(owner, key, fetcher):
 *   online  -> call the server, save the answer, return it  (fromCache: false)
 *   offline -> server unreachable (no response at all): return the saved copy
 *              with the time it was saved                      (fromCache: true)
 *   any HTTP error (401, 403, 404, 500 ...) is passed through: a cached copy
 *   must never hide "you are not allowed to see this any more".
 *
 * Health data on a shared computer: everything for an owner is wiped on
 * logout (clearOwner), and copies older than MAX_AGE_DAYS are not shown.
 */
import { db } from './db'

export const MAX_AGE_DAYS = 30

export async function cached(owner, key, fetcher, { now = () => Date.now() } = {}) {
  const id = `${owner}|${key}`
  try {
    const response = await fetcher()
    try {
      await db().cache.put({ key: id, owner, value: response.data, savedAt: now() })
    } catch { /* storage full or blocked: still return the live answer */ }
    return { data: response.data, fromCache: false, savedAt: now() }
  } catch (err) {
    if (err?.response) throw err
    const row = await db().cache.get(id).catch(() => null)
    if (!row || now() - row.savedAt > MAX_AGE_DAYS * 86_400_000) throw err
    return { data: row.value, fromCache: true, savedAt: row.savedAt }
  }
}

export async function clearOwner(owner) {
  try {
    await db().cache.where('owner').equals(owner).delete()
  } catch { /* nothing stored */ }
}

export async function clearAllCaches() {
  try { await db().cache.clear() } catch { /* nothing stored */ }
}
