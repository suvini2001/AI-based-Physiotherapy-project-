import 'fake-indexeddb/auto'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { openDb, setDb, db } from '../../src/offline/db.js'
import { enqueue, flush, pending, rejectedItems, exportAll, backoffMs, classify } from '../../src/offline/outbox.js'
import { cached, clearOwner } from '../../src/offline/readCache.js'
import { startSyncTriggers } from '../../src/offline/syncTriggers.js'
import { buildDays } from '../../src/components/AdherenceCalendar.jsx'
import { targetBand } from '../../src/live/targetBand.js'
import { sinceText } from '../../src/utils/attention.js'

const httpError = (status, headers = {}) => Object.assign(new Error(`HTTP ${status}`), { response: { status, headers, data: { detail: `status ${status}` } } })
const netError = () => new Error('Network Error')
let n = 0

beforeEach(async () => {
  n += 1
  setDb(openDb(`test-${n}`))
})

describe('outbox (offline storage gate)', () => {
  it('5 sessions survive closing and reopening the app', async () => {
    for (let i = 0; i < 5; i++) await enqueue('patient:1', 'finish_ai_session', { ai_session_id: `s${i}` })
    db().close()
    setDb(openDb(`test-${n}`))                         // "reopen the app": a new connection to the same database
    expect((await pending('patient:1')).map(x => x.payload.ai_session_id)).toEqual(['s0', 's1', 's2', 's3', 's4'])
  })

  it('deletes only after the server confirms', async () => {
    await enqueue('patient:1', 'k', { n: 1 })
    let calls = 0
    const r = await flush('patient:1', { k: async () => { calls += 1; throw netError() } }, { force: true })
    expect(r.retry).toBe(1)
    expect(await pending('patient:1')).toHaveLength(1)
    const ok = await flush('patient:1', { k: async () => ({ data: {} }) }, { force: true })
    expect(ok.sent).toBe(1)
    expect(await pending('patient:1')).toHaveLength(0)
    expect(calls).toBe(1)
  })

  it('500 and timeouts back off; 429 honours Retry-After', async () => {
    let now = 1_000_000
    await enqueue('patient:1', 'k', {}, now)
    await flush('patient:1', { k: async () => { throw httpError(500) } }, { now: () => now })
    let [item] = await pending('patient:1')
    expect(item.attempts).toBe(1)
    expect(item.nextAttemptAt - now).toBe(2000)
    now += 1000                                       // not due yet: not sent
    const skipped = await flush('patient:1', { k: async () => { throw new Error('should not be called') } }, { now: () => now })
    expect(skipped.retry).toBe(1)
    now += 1500
    await flush('patient:1', { k: async () => { throw httpError(429, { 'retry-after': '30' }) } }, { now: () => now });
    [item] = await pending('patient:1')
    expect(item.nextAttemptAt - now).toBe(30000)
    expect(backoffMs(10)).toBe(60000)
  })

  it('401 keeps everything and stops the flush', async () => {
    await enqueue('patient:1', 'k', { n: 1 })
    await enqueue('patient:1', 'k', { n: 2 })
    const send = vi.fn(async () => { throw httpError(401) })
    const r = await flush('patient:1', { k: send }, { force: true })
    expect(r.auth).toBe(true)
    expect(send).toHaveBeenCalledTimes(1)
    expect(await pending('patient:1')).toHaveLength(2)
  })

  it('400/410 move the item to the rejected list, and export includes it', async () => {
    await enqueue('patient:1', 'k', { n: 1 })
    const r = await flush('patient:1', { k: async () => { throw httpError(410) } }, { force: true })
    expect(r.rejected).toBe(1)
    expect(await pending('patient:1')).toHaveLength(0)
    const [rej] = await rejectedItems('patient:1')
    expect(rej.status).toBe(410)
    const file = await exportAll('patient:1')
    expect(file.rejected).toHaveLength(1)
    expect(classify(httpError(400))).toBe('reject')
    expect(classify(httpError(503))).toBe('retry')
  })

  it('one patient never flushes another patient’s items', async () => {
    await enqueue('patient:2', 'k', {})
    const send = vi.fn(async () => ({}))
    await flush('patient:1', { k: send }, { force: true })
    expect(send).not.toHaveBeenCalled()
  })
})

describe('read cache (doctor offline review)', () => {
  it('online saves, offline serves the saved copy, HTTP errors pass through', async () => {
    const live = await cached('clinician:DR1', 'patients', async () => ({ data: [1, 2] }), { now: () => 5 })
    expect(live).toEqual({ data: [1, 2], fromCache: false, savedAt: 5 })
    const off = await cached('clinician:DR1', 'patients', async () => { throw netError() }, { now: () => 6 })
    expect(off).toEqual({ data: [1, 2], fromCache: true, savedAt: 5 })
    await expect(cached('clinician:DR1', 'patients', async () => { throw httpError(403) })).rejects.toThrow('HTTP 403')
  })

  it('logout wipes the copies; old copies are not shown', async () => {
    await cached('clinician:DR1', 'p', async () => ({ data: 1 }), { now: () => 0 })
    await expect(cached('clinician:DR1', 'p', async () => { throw netError() }, { now: () => 31 * 86_400_000 })).rejects.toThrow()
    await clearOwner('clinician:DR1')
    await expect(cached('clinician:DR1', 'p', async () => { throw netError() }, { now: () => 1 })).rejects.toThrow()
  })
})

describe('sync triggers', () => {
  it('runs on open, when back online and every 60 s', async () => {
    vi.useFakeTimers()
    const listeners = {}
    const target = { addEventListener: (k, f) => { listeners[k] = f }, removeEventListener: () => {} }
    const why = []
    const stop = startSyncTriggers(w => why.push(w), { target })
    listeners.online()
    vi.advanceTimersByTime(60_000)
    stop()
    vi.advanceTimersByTime(60_000)
    expect(why).toEqual(['app-open', 'online', 'timer'])
    vi.useRealTimers()
  })
})

describe('dashboard helpers', () => {
  it('adherence calendar counts days and target met', () => {
    const today = new Date(2026, 11, 12)
    const { days, active, metDays } = buildDays([
      { date: '2026-12-12', total_reps: 10 }, { date: '2026-12-12', total_reps: 2 },
      { date: '2026-12-10', total_reps: 3 },
    ], 10, 5, today)
    expect(days.at(-1).key).toBe('2026-12-12')
    expect(days[0].date.getDay()).toBe(1)             // columns start on Monday
    expect(active).toBe(2)
    expect(metDays).toBe(1)
  })

  it('target band follows the exercise direction', () => {
    expect(targetBand('elbow_flexion', 100, [160, 120, 90])).toMatchObject({ y1: 60, y2: 160 })
    expect(targetBand('shoulder_abduction', 90, [20, 60])).toMatchObject({ y1: 20, y2: 110 })
    expect(targetBand('elbow_flexion', null, [160])).toBeNull()
  })

  it('last synced text', () => {
    const now = Date.parse('2026-12-12T12:00:00Z')
    expect(sinceText(null, now)).toBe('never')
    expect(sinceText('2026-12-12T11:30:00Z', now)).toBe('30 min ago')
    expect(sinceText('2026-12-09T12:00:00Z', now)).toBe('3 days ago')
  })
})
