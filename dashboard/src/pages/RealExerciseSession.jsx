import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { BASE, patientClient, clearPatientSession } from '../api'
import { usePatient } from '../context/PatientContext'
import ConnectionBadge from '../components/ConnectionBadge'
import { queueFinish, usePatientSync } from '../offline/patientSync'

// Short network drops are ridden out: frames pause and retry, the session stays
// open on the server (it waits 60 s for a frame), and the badge says what is
// happening. Only after this long without an answer do we give up.
const OUTAGE_LIMIT_MS = 45_000
const isNetworkError = err => !err.response || err.code === 'ECONNABORTED' || err.response.status >= 500

const terminal = new Set(['COMPLETE', 'CALIBRATION_FAILED', 'TRACKING_LOST'])
const errorMessage = error => typeof error.response?.data?.detail === 'string'
  ? error.response.data.detail : error.message || 'The AI connection failed. Stop and restart.'

const LINKS = [[11, 12], [11, 13], [13, 15], [12, 14], [14, 16], [11, 23], [12, 24], [23, 24],
  [23, 25], [25, 27], [24, 26], [26, 28]]
const clip = text => (text || '').split('—').pop().trim()

export default function RealExerciseSession() {
  const patient = usePatient()
  const navigate = useNavigate()
  const [params] = useSearchParams()
  // Self-selected practice comes from the dashboard buttons; otherwise use the prescription.
  const chosenExercise = ['elbow_flexion', 'shoulder_abduction'].includes(params.get('exercise')) ? params.get('exercise') : null
  const video = useRef(null)
  const stream = useRef(null)
  const sessionId = useRef(null)
  const generation = useRef(0)
  const timer = useRef(null)
  const token = useRef(sessionStorage.getItem('patient_token'))
  const [side, setSide] = useState(params.get('side') === 'left' ? 'left' : 'right')
  const [targetReps, setTargetReps] = useState(5)
  const [consent, setConsent] = useState(false)
  const [status, setStatus] = useState('idle')
  const [measurement, setMeasurement] = useState(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(null)
  const [prescription, setPrescription] = useState(null)
  const [link, setLink] = useState({ status: 'offline', level: 0 })
  const [queuedNote, setQueuedNote] = useState('')
  const outageSince = useRef(null)
  const finishRef = useRef(null)
  usePatientSync()
  const overlay = useRef(null)
  // The exact frame the AI analysed. Drawing it under the skeleton keeps them aligned,
  // instead of laying a slightly old skeleton over the live (newer) video.
  const shownFrame = useRef(null)
  const heard = useRef({ phase: null, reps: 0, attempt: 0, warnAt: 0 })
  const [voice, setVoice] = useState(true)
  const voiceRef = useRef(true)

  // Spoken cues are queued, never cut off. kind: 'phase' | 'rep' | 'attempt' | 'final' | 'hint'.
  // Only the newest waiting cue of the same kind is kept, so a slow voice cannot build a backlog.
  const speechQueue = useRef([])

  function pumpSpeech() {
    try {
      const synth = window.speechSynthesis
      if (synth.speaking || synth.pending) return
      const next = speechQueue.current.shift()
      if (!next) return
      const utterance = new SpeechSynthesisUtterance(next.text)
      utterance.rate = 0.95
      utterance.onend = pumpSpeech
      utterance.onerror = pumpSpeech
      synth.speak(utterance)
    } catch { /* camera analysis remains usable without speech */ }
  }

  function stopSpeech() {
    speechQueue.current = []
    try { window.speechSynthesis?.cancel() } catch { /* optional speech */ }
  }

  function speak(text, kind = 'hint') {
    if (!voiceRef.current || !text || !('speechSynthesis' in window)) return
    const busy = window.speechSynthesis.speaking || speechQueue.current.length > 0
    if (kind === 'hint' && busy) return            // low-priority tips never wait in line
    if (kind !== 'final') speechQueue.current = speechQueue.current.filter(m => m.kind !== kind)
    speechQueue.current.push({ text, kind })
    pumpSpeech()
  }

  // Same spoken cues as demo_cv.py: phase prompts, rep count, quality and fault hints.
  function announce(data) {
    const h = heard.current
    // Rep first, so the last rep is spoken before "Session complete".
    if (data.rep_count > h.reps) {
      h.reps = data.rep_count
      const rep = data.last_rep
      // Partial reps count too; say how far they went against the calibrated range.
      const cue = rep?.partial
        ? `${rep.completion_pct} percent of your range. ${rep.faults?.length ? clip(rep.faults[0]) : 'Try to go a little further.'}`
        : rep && rep.quality_score < 70 && rep.faults?.length ? clip(rep.faults[0])
          : rep && rep.quality_score >= 85 ? 'Good' : ''
      speak(`Rep ${data.rep_count}. ${cue}`, 'rep')
    }
    if (data.attempt_seq > h.attempt) {
      h.attempt = data.attempt_seq
      speak(clip(data.attempt_msg), 'attempt')
    }
    if (data.phase !== h.phase) {
      h.phase = data.phase
      if (data.phase === 'READY') speak(chosenExercise === 'shoulder_abduction'
        ? 'Get ready. Stand still, facing the camera, with your whole upper body in view.'
        : 'Get ready. Stand still with your whole upper body in view.', 'phase')
      else if (data.phase === 'CALIB') speak('Move slowly through your comfortable range. Stop if you feel pain.', 'phase')
      else if (data.phase === 'COUNT') speak('Good. Begin your exercise now.', 'phase')
      else if (data.phase === 'CALIBRATION_FAILED') speak('Calibration failed. Please restart.', 'final')
      else if (data.phase === 'TRACKING_LOST') speak('Tracking lost. Please restart.', 'final')
      else if (data.phase === 'COMPLETE') speak('Well done. Session complete.', 'final')
    }
    if (!data.tracking && data.phase !== 'READY' && Date.now() - h.warnAt > 6000 && /face|visible/i.test(data.feedback || '')) {
      h.warnAt = Date.now()
      speak(clip(data.feedback))
    }
  }

  function releaseCamera() {
    stream.current?.getTracks().forEach(track => track.stop())
    stream.current = null
    if (video.current) video.current.srcObject = null
    shownFrame.current?.close?.()
    shownFrame.current = null
  }

  function discardId(id) {
    // Capture credentials before logout clears browser storage. No image in cleanup requests.
    return fetch(`${BASE}/patient/me/ai-sessions/${id}`, {
      method: 'DELETE', headers: { Authorization: `Bearer ${token.current}` }, keepalive: true,
    }).catch(() => {})
  }

  function cleanup() {
    generation.current += 1
    stopSpeech()
    clearTimeout(timer.current)
    releaseCamera()
    const id = sessionId.current
    sessionId.current = null
    if (id) discardId(id)
  }

  useEffect(() => {
    function leave() { cleanup() }
    window.addEventListener('pagehide', leave)
    return () => { window.removeEventListener('pagehide', leave); cleanup() }
    // Refs hold resources; cleanup must not restart when measurements change.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  async function start() {
    if (status === 'starting' || status === 'running' || !consent) return
    const run = ++generation.current
    heard.current = { phase: null, reps: 0, attempt: 0, warnAt: 0 }
    setStatus('starting'); setError(''); setSaved(null); setMeasurement(null)
    try {
      if (!navigator.mediaDevices?.getUserMedia) throw new Error('Camera access requires localhost or HTTPS.')
      const media = await navigator.mediaDevices.getUserMedia({ video: { width: 640, height: 480 }, audio: false })
      if (run !== generation.current) { media.getTracks().forEach(track => track.stop()); return }
      stream.current = media
      video.current.srcObject = media
      await video.current.play()
      if (run !== generation.current) return
      const { data } = await patientClient.post('/patient/me/ai-sessions',
        chosenExercise ? { side, exercise: chosenExercise, target_reps: targetReps } : { side }, { timeout: 200000 })
      if (run !== generation.current) { discardId(data.session_id); return }
      sessionId.current = data.session_id
      setPrescription(data.prescription)
      setStatus('running')
      setLink({ status: 'live', level: 0 })
      outageSince.current = null
      const canvas = document.createElement('canvas')
      canvas.width = 640; canvas.height = 480
      const ctx = canvas.getContext('2d')
      async function nextFrame() {
        const frameStart = performance.now()
        if (run !== generation.current) return
        try {
          const element = video.current
          if (!element?.videoWidth || !stream.current?.active) throw new Error('Camera stopped. Restart the session.')
          // Preserve aspect ratio; do not mirror frames sent to the research pipeline.
          const scale = Math.min(640 / element.videoWidth, 480 / element.videoHeight)
          const w = element.videoWidth * scale, h = element.videoHeight * scale
          ctx.fillStyle = 'black'; ctx.fillRect(0, 0, 640, 480)
          ctx.drawImage(element, (640 - w) / 2, (480 - h) / 2, w, h)
          let jpeg = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.7))
          if (jpeg && jpeg.size > 256 * 1024) jpeg = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.4))
          if (run !== generation.current) return
          if (!jpeg || jpeg.size > 256 * 1024) throw new Error('Could not capture a camera frame within the 256 KiB limit.')
          const shot = typeof createImageBitmap === 'function' ? await createImageBitmap(canvas).catch(() => null) : null
          const response = await patientClient.post(`/patient/me/ai-sessions/${data.session_id}/frame`, jpeg, {
            headers: { 'Content-Type': 'image/jpeg' }, timeout: 25000,
          })
          if (run !== generation.current) { shot?.close?.(); return }
          // Connection badge from how long the server took to answer this frame.
          const took = performance.now() - frameStart
          outageSince.current = null
          setLink({ status: 'live', level: took > 1500 ? 2 : took > 600 ? 1 : 0 })
          shownFrame.current?.close?.()
          shownFrame.current = shot
          setMeasurement(response.data)
          announce(response.data)
          if (terminal.has(response.data.phase)) {
            setStatus('finished'); releaseCamera()
            // Target reached: show the summary straight away.
            if (response.data.phase === 'COMPLETE') finishRef.current?.()
            return
          }
          // One outstanding frame only: slow inference cannot build a frame queue.
          timer.current = setTimeout(nextFrame, Math.max(10, 60 - (performance.now() - frameStart)))
        } catch (err) {
          if (run !== generation.current) return
          if (err.response?.status === 429) { timer.current = setTimeout(nextFrame, 500); return }
          if (isNetworkError(err)) {
            const since = outageSince.current ?? (outageSince.current = Date.now())
            if (Date.now() - since < OUTAGE_LIMIT_MS) {
              setLink({ status: navigator.onLine === false ? 'offline' : 'reconnecting', level: 3 })
              const wait = Math.min(5000, 500 * 2 ** Math.min(4, Math.floor((Date.now() - since) / 2000)))
              timer.current = setTimeout(nextFrame, wait)
              return
            }
          }
          setLink({ status: 'offline', level: 0 })
          cleanup(); setStatus('idle'); setError(errorMessage(err))
        }
      }
      nextFrame()
    } catch (err) {
      if (run !== generation.current) return
      cleanup(); setStatus('idle'); setError(errorMessage(err))
    }
  }

  function stop() {
    cleanup(); setStatus('idle'); setMeasurement(null); setError(''); setSaved(null)
  }

  async function save() {
    const id = sessionId.current
    if (!id) return
    const run = ++generation.current
    clearTimeout(timer.current); releaseCamera(); setStatus('saving'); setError('')
    try {
      const { data } = await patientClient.post(`/patient/me/ai-sessions/${id}/finish`, null, { timeout: 30000 })
      if (run !== generation.current) return
      setSaved(data); setStatus('saved')
      sessionId.current = null
      discardId(id)
    } catch (err) {
      if (run !== generation.current) return
      if (isNetworkError(err)) {
        // No answer: keep the save request on this device and send it as soon
        // as the network is back. The server holds the result for 5 minutes.
        await queueFinish(id).catch(() => {})
        sessionId.current = null
        cleanup()
        setStatus('idle')
        setQueuedNote('No connection right now. Your result is kept on this device and will upload by itself when you are back online. Keep this app open for the next few minutes if you can.')
        return
      }
      if ([404, 410].includes(err.response?.status)) {
        // The server says this session is gone. Do not retry or DELETE the stale ID.
        sessionId.current = null
        cleanup()
        setStatus('idle')
        setMeasurement(null)
        setSaved(null)
        setError('Your exercise session has expired or is unavailable. Check your session history and start a new session.')
        return
      }
      setError(errorMessage(err)); setStatus('finished')
    }
  }

  finishRef.current = save
  voiceRef.current = voice
  useEffect(() => {
    const canvas = overlay.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    ctx.clearRect(0, 0, canvas.width, canvas.height)
    if (status !== 'running') return
    if (shownFrame.current) ctx.drawImage(shownFrame.current, 0, 0, canvas.width, canvas.height)
    const points = measurement?.landmarks
    if (!points?.length) return
    const at = {}
    points.forEach(([i, x, y]) => { at[i] = [x * canvas.width, y * canvas.height] })
    ctx.lineWidth = 5; ctx.strokeStyle = '#5EEAD4'; ctx.lineCap = 'round'
    LINKS.forEach(([a, b]) => {
      if (at[a] && at[b]) { ctx.beginPath(); ctx.moveTo(...at[a]); ctx.lineTo(...at[b]); ctx.stroke() }
    })
    const joint = measurement.joint_ids || []
    Object.entries(at).forEach(([i, [x, y]]) => {
      ctx.beginPath(); ctx.arc(x, y, joint.includes(Number(i)) ? 9 : 6, 0, 7)
      ctx.fillStyle = joint.includes(Number(i)) ? '#F4A261' : '#ffffff'; ctx.fill()
    })
    if (measurement.joint_angle != null && joint[1] != null && at[joint[1]]) {
      const [x, y] = at[joint[1]]
      ctx.font = 'bold 30px sans-serif'; ctx.lineWidth = 6; ctx.strokeStyle = '#0B1018'; ctx.fillStyle = '#ffffff'
      const label = `${measurement.joint_angle.toFixed(0)}°`
      ctx.strokeText(label, x + 14, y - 8); ctx.fillText(label, x + 14, y - 8)
    }
  }, [measurement, status])
  const busy = status === 'starting' || status === 'running' || status === 'saving'
  const reps = measurement?.rep_count || 0
  const target = chosenExercise ? targetReps : (prescription?.target_reps || patient?.target_reps)
  const exerciseName = (chosenExercise || prescription?.exercise || patient?.exercise || 'No prescription').replaceAll('_', ' ')
  const summary = saved?.summary
  const PHASE_LABEL = { idle: 'Ready', starting: 'Starting…', running: 'Running', saving: 'Saving…', finished: 'Finished',
    READY: 'Get ready', CALIB: 'Calibrating', COUNT: 'Counting reps', COMPLETE: 'Complete',
    CALIBRATION_FAILED: 'Calibration failed', TRACKING_LOST: 'Tracking lost' }
  const lastRep = measurement?.last_rep
  const ringPct = target ? Math.min(1, reps / target) : 0
  const RING = 2 * Math.PI * 84
  const field = 'rounded-xl border border-[#3A4B63] bg-stage-panel px-3 py-2 text-white'

  return (
    <div className="min-h-screen bg-stage font-sans text-white">
      <nav className="flex items-center justify-between px-6 py-4">
        <Link to="/patient/session" onClick={cleanup} className="text-sm font-semibold text-brand-300 hover:text-white">← Home</Link>
        <button onClick={() => { cleanup(); clearPatientSession(); navigate('/patient', { replace: true }) }}
          className="h-10 rounded-xl border border-[#3A4B63] px-4 text-sm hover:bg-stage-panel">Sign out</button>
      </nav>

      <main className="mx-auto flex max-w-[1280px] flex-wrap gap-6 px-6 pb-10">
        <section aria-label="Camera" className="min-w-0 flex-[999_1_560px] space-y-4">
          <div className="relative aspect-[4/3] w-full overflow-hidden rounded-3xl bg-stage-panel">
            <video ref={video} autoPlay playsInline muted
              className={`absolute inset-0 h-full w-full object-contain ${status === 'running' && measurement ? 'invisible' : ''}`} />
            <canvas ref={overlay} width={640} height={480} className="pointer-events-none absolute inset-0 h-full w-full" />
            <div className="absolute left-4 right-4 top-4 flex flex-wrap justify-between gap-3">
              <span className="flex items-center gap-2 rounded-full bg-stage/80 px-4 py-2.5 text-sm font-semibold">
                <span className={`h-2.5 w-2.5 rounded-full ${status === 'running' ? 'bg-[#22C55E]' : 'bg-[#8A93A0]'}`} />
                {PHASE_LABEL[measurement?.phase || status] || (measurement?.phase || status)}
              </span>
              {status === 'running' && <ConnectionBadge status={link.status} level={link.level} />}
              <span className="rounded-full bg-stage/80 px-4 py-2.5 text-sm capitalize">{exerciseName}{chosenExercise || prescription ? ` · ${side} side` : ''}</span>
            </div>
            <p role="status" className="absolute bottom-4 left-4 right-4 rounded-2xl bg-stage/90 px-5 py-4 text-[17px]">
              {measurement?.feedback || 'Tick the consent box, then press Start. Your camera opens and feedback appears here.'}
            </p>
          </div>

          {chosenExercise === 'shoulder_abduction'
            ? <p className="text-sm text-ink-soft">Stand facing the camera, 2–3 m away, both shoulders and hips in view. Raise your {side} arm out to the side.</p>
            : chosenExercise === 'elbow_flexion'
              ? <p className="text-sm text-ink-soft">Turn side-on to the camera with your {side} side nearest it, 2–3 m away, upper body in view. Bend and straighten your {side} elbow.</p> : null}
          {measurement && <p className="text-xs text-ink-soft">Tracking: {measurement.tracking ? 'visible' : 'unavailable'} · Angle source: {measurement.angle_source || 'none'} · Movement: {measurement.state}</p>}
          <p className="rounded-2xl bg-stage-panel p-4 text-xs leading-relaxed text-ink-soft">
            Real pose-based research measurements, not a simulation, and not clinically validated. Frames are sent to your configured AI server and are not stored as video.
            {chosenExercise ? ' Free practice: use an exercise approved by your clinician and stop if you feel pain. Practice results are saved for your physiotherapist to review.' : ' The prescribed ROM is recorded for clinician review; calibration uses your observed range.'}
          </p>
        </section>

        <aside className="flex flex-[1_1_320px] flex-col gap-4">
          <div className="flex flex-col items-center gap-2 rounded-3xl bg-stage-panel p-6">
            <svg width="200" height="200" viewBox="0 0 200 200" role="img" aria-label={`${reps} of ${target ?? 'unknown'} repetitions done`}>
              <circle cx="100" cy="100" r="84" stroke="#243042" strokeWidth="16" fill="none" />
              {ringPct > 0 && (
                <circle cx="100" cy="100" r="84" stroke="#14B8A6" strokeWidth="16" fill="none" strokeLinecap="round"
                  strokeDasharray={`${RING * ringPct} ${RING}`} transform="rotate(-90 100 100)" />
              )}
              <text x="100" y="104" textAnchor="middle" fontFamily="Space Grotesk, sans-serif" fontSize="56" fontWeight="700" fill="#FFFFFF">{reps}</text>
              <text x="100" y="134" textAnchor="middle" fontFamily="Inter, sans-serif" fontSize="15" fill="#A9B6C6">of {target ?? '—'} reps</text>
            </svg>
            <p className="text-sm text-ink-soft">Reps count when your arm comes back</p>
          </div>

          {lastRep && (
            <div className="flex flex-col gap-3 rounded-3xl bg-stage-panel p-5">
              <div className="flex items-center justify-between">
                <h2 className="text-[15px] font-semibold">Last rep</h2>
                {lastRep.completion_pct != null && (
                  <span className={`rounded-full px-3 py-1.5 text-xs font-bold ${lastRep.partial ? 'bg-warm-300 text-[#2A1300]' : 'bg-brand-400 text-ink'}`}>
                    {lastRep.partial ? `Partial · ${lastRep.completion_pct}%` : `Full · ${lastRep.completion_pct}%`}
                  </span>
                )}
              </div>
              {lastRep.completion_pct != null && (
                <>
                  <div className="h-3 rounded-full bg-stage-track">
                    <div className={`h-3 rounded-full ${lastRep.partial ? 'bg-warm-300' : 'bg-brand-400'}`} style={{ width: `${Math.min(100, lastRep.completion_pct)}%` }} />
                  </div>
                  <div className="flex justify-between text-xs text-ink-soft"><span>Rest</span><span>Your calibrated full range</span></div>
                </>
              )}
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div className="rounded-2xl bg-stage-panel p-4"><p className="text-[13px] text-ink-soft">Angle</p><p className="font-display text-3xl font-semibold">{measurement?.joint_angle == null ? '—' : `${measurement.joint_angle.toFixed(0)}°`}</p></div>
            <div className="rounded-2xl bg-stage-panel p-4"><p className="text-[13px] text-ink-soft">Last rep quality</p><p className="font-display text-3xl font-semibold text-brand-300">{lastRep?.quality_score == null ? '—' : `${Number(lastRep.quality_score).toFixed(0)}%`}</p></div>
          </div>

          <div className="flex flex-col gap-3 rounded-2xl bg-stage-panel p-4 text-[15px]">
            <label className="flex items-center justify-between gap-3">
              Voice guidance
              <input type="checkbox" checked={voice} onChange={e => { setVoice(e.target.checked); if (!e.target.checked) stopSpeech() }} className="h-5 w-5 accent-brand-400" />
            </label>
            {chosenExercise ? (
              <label className="flex items-center justify-between gap-3">Repetitions to do
                <select value={targetReps} disabled={busy || status === 'finished'} onChange={e => setTargetReps(Number(e.target.value))} className={field}>
                  {[3, 5, 8, 10].map(n => <option key={n} value={n}>{n}</option>)}
                </select>
              </label>
            ) : (
              <label className="flex items-center justify-between gap-3">Arm to analyse
                <select value={side} disabled={busy || status === 'finished'} onChange={e => setSide(e.target.value)} className={field}>
                  <option value="right">Right</option><option value="left">Left</option>
                </select>
              </label>
            )}
            <label className="flex items-start gap-3 text-sm text-ink-soft">
              <input type="checkbox" checked={consent} disabled={busy} onChange={e => setConsent(e.target.checked)} className="mt-0.5 h-5 w-5 flex-shrink-0 accent-brand-400" />
              I agree to send camera frames to the AI server for this research session.
            </label>
          </div>

          {error && <p role="alert" className="rounded-2xl bg-alert-100 p-4 text-sm text-alert-800">{error}</p>}
          {queuedNote && <p role="status" className="rounded-2xl bg-amber-100 p-4 text-sm text-amber-900">{queuedNote}</p>}
          {status === 'running' && link.status !== 'live' && (
            <p role="status" className="rounded-2xl bg-sky-100 p-4 text-sm text-sky-900">Connection lost. The exercise is paused and will carry on by itself when the network is back.</p>
          )}

          <div className="mt-auto flex flex-col gap-3">
            <button onClick={start} disabled={busy || status === 'finished' || !consent || (!chosenExercise && !patient?.has_prescription)}
              className="h-14 rounded-2xl bg-brand-400 font-bold text-ink transition-colors hover:bg-brand-300 disabled:opacity-50">{status === 'starting' ? 'Starting AI…' : 'Start'}</button>
            <div className="flex gap-3">
              <button onClick={stop} disabled={status === 'idle' || status === 'saving'}
                className="h-14 flex-1 rounded-2xl border border-[#3A4B63] font-semibold disabled:opacity-50">Reset</button>
              <button onClick={save} disabled={!sessionId.current || reps < 1 || status === 'saving'}
                className="h-14 flex-1 rounded-2xl bg-white font-bold text-stage disabled:opacity-50">{status === 'saving' ? 'Saving…' : 'Finish session'}</button>
            </div>
          </div>
        </aside>

        {saved && (
          <section role="status" className="w-full space-y-4 rounded-3xl bg-white p-6 text-ink">
            <h2 className="font-display text-2xl font-semibold">Session summary</h2>
            <p>{saved.saved ? `Saved ${saved.total_reps} repetitions. Your physiotherapist can review this session.` : saved.reason}</p>
            {summary && (
              <>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <div className="rounded-2xl bg-canvas p-4"><p className="text-sm text-muted">Repetitions</p><p className="font-display text-3xl font-semibold">{summary.total_reps}</p></div>
                  <div className="rounded-2xl bg-canvas p-4"><p className="text-sm text-muted">Mean range of motion</p><p className="font-display text-3xl font-semibold">{summary.mean_rom == null ? '—' : `${summary.mean_rom.toFixed(0)}°`}</p></div>
                  <div className="rounded-2xl bg-canvas p-4"><p className="text-sm text-muted">Mean quality</p><p className="font-display text-3xl font-semibold text-brand-600">{summary.mean_quality == null ? '—' : summary.mean_quality.toFixed(0)}</p></div>
                </div>
                {summary.reps.length > 0 && (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[520px] text-left text-sm">
                      <thead><tr className="text-xs uppercase tracking-wider text-muted"><th className="py-2">Rep</th><th>ROM</th><th>Time</th><th>Quality</th><th>Feedback</th></tr></thead>
                      <tbody>
                        {summary.reps.map(rep => (
                          <tr key={rep.rep_number} className="border-t border-line">
                            <td className="py-2">{rep.rep_number}</td>
                            <td>{rep.rom?.toFixed(0)}°</td>
                            <td>{rep.duration_s?.toFixed(1)} s</td>
                            <td>{rep.quality_score?.toFixed?.(0) ?? '—'}</td>
                            <td>{rep.faults?.length ? rep.faults.join('; ') : 'Good form'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </>
            )}
            <div className="flex flex-wrap items-center gap-4">
              <button onClick={() => { cleanup(); setStatus('idle'); setMeasurement(null); setSaved(null) }}
                className="h-12 rounded-xl bg-brand-600 px-5 font-semibold text-white">Do another set</button>
              <Link className="font-semibold text-brand-600" to="/patient/session">Back to home</Link>
            </div>
          </section>
        )}
      </main>
    </div>
  )
}
