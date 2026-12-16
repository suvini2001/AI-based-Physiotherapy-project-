/**
 * storage.js — ask the browser to keep our data (storage.persist()) and say
 * how much space we use.
 *
 * Without persist() the browser may delete IndexedDB when the phone is low on
 * space; Safari on iPhone also clears it after ~7 days without a visit unless
 * the app is added to the home screen. persist() is a request: Chrome grants
 * it for installed or often-used sites, Firefox may ask the user, Safari
 * grants it to home-screen apps.
 */
export async function storageState() {
  const s = globalThis.navigator?.storage
  if (!s) return { supported: false, persisted: false, usage: null, quota: null }
  const [persisted, est] = await Promise.all([
    s.persisted ? s.persisted().catch(() => false) : false,
    s.estimate ? s.estimate().catch(() => ({})) : {},
  ])
  return { supported: true, persisted: !!persisted, usage: est.usage ?? null, quota: est.quota ?? null }
}

export async function requestPersist() {
  const s = globalThis.navigator?.storage
  if (!s?.persist) return false
  try { return await s.persist() } catch { return false }
}

export function formatBytes(n) {
  if (n == null) return '—'
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(0)} KB`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`
  return `${(n / 1024 ** 3).toFixed(1)} GB`
}

export function isIos() {
  const ua = globalThis.navigator?.userAgent || ''
  return /iPhone|iPad|iPod/.test(ua) || (ua.includes('Mac') && 'ontouchend' in (globalThis.document || {}))
}

export function isStandalone() {
  return globalThis.matchMedia?.('(display-mode: standalone)').matches || globalThis.navigator?.standalone === true
}
