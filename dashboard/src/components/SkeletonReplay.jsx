import { useEffect, useRef, useState } from 'react'
import { api } from '../api'
import SkeletonCanvas from './SkeletonCanvas'

const STATE_NAMES = ['READY', 'CALIB', 'COUNT', 'COMPLETE', 'TRACKING_LOST', 'CALIBRATION_FAILED']

/** Replays a stored skeleton recording (format skeleton.v1) of one session. */
export default function SkeletonReplay({ sessionId }) {
  const [doc, setDoc] = useState(null)
  const [error, setError] = useState('')
  const [i, setI] = useState(0)
  const [playing, setPlaying] = useState(false)
  const timer = useRef(null)

  useEffect(() => {
    let active = true
    setDoc(null); setError(''); setI(0); setPlaying(false)
    api.getReplay(sessionId)
      .then(r => { if (active) setDoc(r.data) })
      .catch(err => {
        if (!active) return
        setError(err.response?.status === 404
          ? 'No skeleton recording for this session (it was recorded before replays existed, or on a device that did not upload one).'
          : 'Could not load the recording.')
      })
    return () => { active = false }
  }, [sessionId])

  useEffect(() => {
    clearTimeout(timer.current)
    if (!playing || !doc) return
    if (i >= doc.frames.length - 1) { setPlaying(false); return }
    const dt = (doc.frames[i + 1][0] - doc.frames[i][0]) * 1000
    timer.current = setTimeout(() => setI(n => n + 1), Math.max(10, Math.min(1000, dt)))
    return () => clearTimeout(timer.current)
  }, [playing, i, doc])

  if (error) return <p className="text-sm text-muted">{error}</p>
  if (!doc) return <p className="text-sm text-muted">Loading recording…</p>
  if (!doc.frames.length) return <p className="text-sm text-muted">The recording is empty.</p>

  const [t, angle, reps, state, landmarks] = doc.frames[i]
  return (
    <div className="flex flex-wrap items-start gap-5">
      <SkeletonCanvas landmarks={landmarks} jointIds={doc.joint_ids} label="Person not tracked in this frame" />
      <div className="min-w-56 space-y-3 text-sm">
        <div className="grid grid-cols-2 gap-2">
          <p className="text-muted">Time</p><p className="font-semibold">{t.toFixed(1)} s</p>
          <p className="text-muted">Angle</p><p className="font-semibold">{angle != null ? `${angle.toFixed(0)}°` : '—'}</p>
          <p className="text-muted">Reps</p><p className="font-semibold">{reps}</p>
          <p className="text-muted">State</p><p className="font-semibold">{STATE_NAMES[state] || '—'}</p>
        </div>
        <div className="flex gap-2">
          <button onClick={() => { if (i >= doc.frames.length - 1) setI(0); setPlaying(p => !p) }}
            className="h-9 rounded-lg bg-ink px-4 text-xs font-semibold text-white hover:bg-ink-2">
            {playing ? 'Pause' : 'Play'}
          </button>
          <button onClick={() => { setPlaying(false); setI(0) }}
            className="h-9 rounded-lg border border-line-strong px-4 text-xs font-semibold">Restart</button>
        </div>
        <label className="block text-xs text-muted">
          Position
          <input type="range" min={0} max={doc.frames.length - 1} value={i}
            onChange={e => { setPlaying(false); setI(Number(e.target.value)) }} className="mt-1 w-full" />
        </label>
        <p className="text-xs text-muted">{doc.frames.length} frames at {doc.fps} per second{doc.side ? ` · ${doc.side} side` : ''}</p>
      </div>
    </div>
  )
}
