import { useCallback, useEffect, useState } from 'react'
import { storageState, requestPersist, formatBytes, isIos, isStandalone } from '../offline/storage'
import { pending, rejectedItems, exportAll, downloadJson } from '../offline/outbox'

/**
 * Patient device panel: is our data safe on this phone, is anything waiting to
 * upload, and a way to get it out if uploading keeps failing.
 *   - storage.persist() status + space used (and a button to ask for it)
 *   - install prompt (Android/desktop Chrome) or "Add to Home Screen" steps (iPhone)
 *   - outbox: items waiting, items the server refused, "Upload now", "Export"
 */
export default function DeviceStoragePanel({ owner, onFlush, version = 0 }) {
  const [storage, setStorage] = useState(null)
  const [waiting, setWaiting] = useState([])
  const [rejected, setRejected] = useState([])
  const [installEvent, setInstallEvent] = useState(null)
  const [message, setMessage] = useState('')

  const refresh = useCallback(async () => {
    setStorage(await storageState())
    try {
      setWaiting(await pending(owner))
      setRejected(await rejectedItems(owner))
    } catch { /* IndexedDB blocked (private mode): nothing to show */ }
  }, [owner])

  useEffect(() => { refresh() }, [refresh, version])

  useEffect(() => {
    const onPrompt = (e) => { e.preventDefault(); setInstallEvent(e) }
    globalThis.addEventListener('beforeinstallprompt', onPrompt)
    return () => globalThis.removeEventListener('beforeinstallprompt', onPrompt)
  }, [])

  async function keep() {
    const ok = await requestPersist()
    setMessage(ok ? 'This phone will keep your data.' : isIos() && !isStandalone()
      ? 'On iPhone, add the app to your Home Screen first (steps below), then open it from there.'
      : 'The browser said no for now. Using the app often, or installing it, usually changes that.')
    refresh()
  }

  async function install() {
    if (!installEvent) return
    installEvent.prompt()
    await installEvent.userChoice.catch(() => null)
    setInstallEvent(null)
  }

  async function uploadNow() {
    setMessage('Uploading…')
    const r = await onFlush?.({ force: true })
    setMessage(r ? (r.auth ? 'Please sign in again to upload.' : `${r.sent} uploaded, ${r.retry} still waiting${r.rejected ? `, ${r.rejected} refused by the server` : ''}.`) : '')
    refresh()
  }

  async function exportFile() {
    downloadJson(await exportAll(owner), `physiotrack-unsent-${new Date().toISOString().slice(0, 10)}.json`)
  }

  const persisted = storage?.persisted
  return (
    <section className="rounded-3xl border border-line bg-white p-6" aria-labelledby="device-panel-title">
      <h2 id="device-panel-title" className="mb-4 font-display text-lg font-semibold">This device</h2>
      <div className="space-y-4 text-sm">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <p className="font-semibold">{!storage?.supported ? 'Storage status unknown' : persisted ? 'Your data is kept on this device' : 'The browser may clear your data when space is low'}</p>
            <p className="text-xs text-muted">Using {formatBytes(storage?.usage)}{storage?.quota ? ` of ${formatBytes(storage.quota)}` : ''}</p>
          </div>
          {storage?.supported && !persisted && (
            <button onClick={keep} className="h-9 rounded-lg bg-ink px-4 text-xs font-semibold text-white hover:bg-ink-2">Keep my data</button>
          )}
        </div>

        {!isStandalone() && (installEvent ? (
          <button onClick={install} className="h-9 rounded-lg border border-line-strong px-4 text-xs font-semibold">Install the app</button>
        ) : isIos() ? (
          <p className="rounded-xl bg-canvas p-3 text-xs text-[#3D4855]">
            <b>iPhone:</b> tap the Share button, then <b>Add to Home Screen</b>. Open the app from the Home Screen icon:
            Safari only keeps an app’s saved data long term when it is installed this way.
          </p>
        ) : null)}

        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line pt-4">
          <div>
            <p className="font-semibold">{waiting.length === 0 ? 'Everything is uploaded' : `${waiting.length} waiting to upload`}</p>
            {waiting[0]?.lastError && <p className="text-xs text-muted">Last try: {waiting[0].lastError}</p>}
            {rejected.length > 0 && <p className="text-xs text-[#B42318]">{rejected.length} refused by the server (kept here, export to send them to your physio)</p>}
          </div>
          <div className="flex gap-2">
            {waiting.length > 0 && <button onClick={uploadNow} className="h-9 rounded-lg bg-ink px-4 text-xs font-semibold text-white hover:bg-ink-2">Upload now</button>}
            {(waiting.length > 0 || rejected.length > 0) && <button onClick={exportFile} className="h-9 rounded-lg border border-line-strong px-4 text-xs font-semibold">Export to file</button>}
          </div>
        </div>
        {message && <p role="status" className="text-xs text-[#3D4855]">{message}</p>}
      </div>
    </section>
  )
}
