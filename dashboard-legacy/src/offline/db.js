/**
 * db.js — the app's own database inside the browser (IndexedDB, via Dexie).
 * It survives closing the app and restarting the phone. It can be cleared by
 * the browser when space runs low, unless storage.persist() was granted
 * (see storage.js) — iPhones do this after about 7 days without a visit
 * unless the app is installed to the home screen.
 *
 * Tables
 *   outbox    work waiting to reach the server. Deleted ONLY after the server
 *             confirms (2xx). Never deleted on a failure.
 *   rejected  items the server refused with 4xx (not 401): kept so nothing is
 *             lost silently; the user can export them.
 *   cache     copies of server answers for offline reading (doctor read
 *             cache and the patient's own prescription / feedback).
 *             Key = owner + request; value = the JSON answer; savedAt = when.
 */
import Dexie from 'dexie'

export const DB_NAME = 'physiotrack'

export function openDb(name = DB_NAME) {
  const db = new Dexie(name)
  db.version(1).stores({
    outbox: '++id, owner, kind, createdAt, nextAttemptAt',
    rejected: '++id, owner, kind, rejectedAt',
    cache: 'key, owner, savedAt',
  })
  return db
}

let shared = null
export function db() {
  if (!shared) shared = openDb()
  return shared
}

/** For tests: use a fresh database. */
export function setDb(instance) {
  shared = instance
}
