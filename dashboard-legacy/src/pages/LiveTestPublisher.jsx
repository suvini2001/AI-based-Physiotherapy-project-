import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { patientApi } from '../api'
import { LiveClient } from '../live/liveClient'
import { LEVEL_LABEL } from '../live/quality'
import { MOCK_SESSIONS, ReplayProducer } from '../replayProducer'
import ConnectionBadge from '../components/ConnectionBadge'

/**
 * Patient side of the live channel, driven by a recorded demo exercise
 * (replayProducer). Lets the patient (or the team) check that their physio's
 * live view works, and try bad-network switches: drop, jitter, stall.
 *
 * While the socket is down, frames are not kept (only the newest matters) but
 * events (reps) are: they wait in the client and go out after the reconnect.
 */
export default function LiveTestPublisher() {
  const [sessionIdx, setSessionIdx] = useState(0)
  const [drop, setDrop] = useState(0)
  const [jitter, setJitter] = useState(0)
  const [running, setRunning] = useState(false)
  const [status, setStatus] = useState('offline')
  const [level, setLevel] = useState(0)
  const [counts, setCounts] = useState({ sent: 0, dropped: 0, unacked: 0, reps: 0 })
  const client = useRef(null)
  const producer = useRef(null)
  const ticker = useRef(null)


  function start() {
    stop()
    const c = new LiveClient({
      role: 'publisher',
      client: 'replay',
      getTicket: async () => (await patientApi.liveTicket()).data,
      on: { status: (s) => setStatus(s), level: (l) => setLevel(l) },
    })
    const p = new ReplayProducer(MOCK_SESSIONS[sessionIdx], { drop, jitter, loop: true })
    p.onFrame = (buf) => c.sendFrame(buf)
    p.onPose = (landmarks) => c.sendPose(landmarks)
    p.onRep = (rep, fault) => {
      c.sendEvent('rep_done', { rep_count: rep, faults: fault ? [['', 'elbow_too_low', 'body_sway', 'incomplete_rom'][fault]] : [] })
      setCounts(x => ({ ...x, reps: rep }))
    }
    let announced = false              // once per run, not on every reconnect
    c.on.welcome = () => {
      if (!announced) c.sendEvent('session_start', { joint_ids: [12, 14, 16], source: 'replay' })
      announced = true
    }
    client.current = c
    producer.current = p
    c.start()
    p.start()
    ticker.current = setInterval(() => setCounts(x => ({ ...x, sent: c.sent, dropped: c.dropped, unacked: c.unacked.size })), 500)
    setRunning(true)
  }

  function stop() {
    producer.current?.stop()
    if (client.current) {
      client.current.sendEvent('session_end', { source: 'replay' })
      setTimeout(((c) => () => c.stop())(client.current), 300)
    }
    clearInterval(ticker.current)
    client.current = null
    producer.current = null
    setRunning(false)
  }

  // Stop sending when the page is left (refs only: safe to read after unmount).
  useEffect(() => () => {
    producer.current?.stop()
    clearInterval(ticker.current)
    client.current?.stop()
  }, [])

  const offlineRecording = running && status !== 'live'
  return (
    <div className="min-h-screen bg-canvas font-sans">
      <main className="mx-auto flex max-w-xl flex-col gap-4 px-5 py-8">
        <Link to="/patient/session" className="text-sm font-semibold text-brand-600">← Home</Link>
        <h1 className="font-display text-2xl font-semibold">Test the live connection</h1>
        <p className="text-sm text-[#3D4855]">
          Sends a recorded demo exercise (not you) to your live room, so your physiotherapist can check
          their live view. Nothing is saved to your history.
        </p>

        <section className="space-y-4 rounded-3xl border border-line bg-white p-5 text-sm">
          <label className="block">Demo exercise
            <select value={sessionIdx} disabled={running} onChange={e => setSessionIdx(Number(e.target.value))}
              className="mt-1 block w-full rounded-lg border border-line-strong px-3 py-2">
              {MOCK_SESSIONS.map((s, i) => <option key={s.id} value={i}>{s.id.replaceAll('_', ' ')}</option>)}
            </select>
          </label>
          <label className="block">Drop frames: {Math.round(drop * 100)}%
            <input type="range" min={0} max={0.9} step={0.05} value={drop} disabled={running}
              onChange={e => setDrop(Number(e.target.value))} className="block w-full" />
          </label>
          <label className="block">Timing jitter: ±{jitter} ms
            <input type="range" min={0} max={200} step={10} value={jitter} disabled={running}
              onChange={e => setJitter(Number(e.target.value))} className="block w-full" />
          </label>
          <div className="flex flex-wrap gap-2">
            {!running
              ? <button onClick={start} className="h-10 rounded-xl bg-ink px-5 font-semibold text-white">Start sending</button>
              : <button onClick={stop} className="h-10 rounded-xl bg-ink px-5 font-semibold text-white">Stop</button>}
            {running && <button onClick={() => producer.current?.pauseFor(3000)} className="h-10 rounded-xl border border-line-strong px-4">Stall 3 s</button>}
          </div>
        </section>

        <section className="space-y-2 rounded-3xl border border-line bg-white p-5 text-sm">
          <div className="flex items-center justify-between">
            <span className="font-semibold">Connection</span>
            <ConnectionBadge status={running ? status : 'offline'} level={level} />
          </div>
          {offlineRecording && (
            <p role="status" className="rounded-xl bg-amber-50 p-3 text-amber-900">
              Recording offline: reps are kept on this device and sent when the connection is back.
            </p>
          )}
          <p className="text-muted">{LEVEL_LABEL[level]} · frames sent {counts.sent} · skipped {counts.dropped} · reps {counts.reps} · waiting for the server {counts.unacked}</p>
        </section>
      </main>
    </div>
  )
}
