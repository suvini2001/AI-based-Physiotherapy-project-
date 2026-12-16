/**
 * patientSync.js — the patient's outbox, wired to the real API and to the
 * sync triggers. Used by the patient pages (PatientSession, RealExerciseSession).
 *
 * What goes in it: a finished browser session whose "save" request failed
 * because the network dropped. The server keeps the measured result for
 * 5 minutes after the session ends (ai_adapter.py), so the outbox retries
 * quickly (2 s, 4 s ... 60 s) and on every trigger. If the server answers
 * 404/410 the result has expired: the item moves to the rejected list.
 */
import { useCallback, useEffect, useState } from 'react'
import { patientApi, patientOwner } from '../api'
import { flush, enqueue } from './outbox'
import { startSyncTriggers, requestBackgroundSync } from './syncTriggers'

export const SENDERS = {
  finish_ai_session: (p) => patientApi.finishSession(p.ai_session_id),
}

export function flushPatient(opts) {
  return flush(patientOwner(), SENDERS, opts)
}

export async function queueFinish(aiSessionId) {
  await enqueue(patientOwner(), 'finish_ai_session', { ai_session_id: aiSessionId })
  requestBackgroundSync()
}

/** Starts the sync triggers while a patient page is open. `version` changes after each flush. */
export function usePatientSync() {
  const [version, setVersion] = useState(0)
  const [last, setLast] = useState(null)
  const run = useCallback(async (opts) => {
    let result = null
    try { result = await flushPatient(opts) } catch { /* IndexedDB unavailable */ }
    setLast(result)
    setVersion(v => v + 1)
    return result
  }, [])
  useEffect(() => startSyncTriggers(() => run()), [run])
  return { version, last, flushNow: run }
}
