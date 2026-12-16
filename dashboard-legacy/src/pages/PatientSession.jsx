
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { patientApi, clearPatientSession, patientOwner } from '../api'
import { usePatient } from '../context/PatientContext'
import DeviceStoragePanel from '../components/DeviceStoragePanel'
import { usePatientSync } from '../offline/patientSync'

export default function PatientSession() {
  const navigate = useNavigate()

  const patient = usePatient()
  const [ai, setAI] = useState(null)
  const [aiCheck, setAiCheck] = useState(0)
  const [lastSession, setLastSession] = useState(null)
  const [error, setError] = useState('')
  const [feedback, setFeedback] = useState(null)
  const [coaching, setCoaching] = useState(null)   // agent coaching, shown only once the physio approved it
  const sync = usePatientSync()       // uploads anything left on this device (app open, online, every 60 s)
  useEffect(() => {
    let active = true
    patientApi.feedback().then(({ data }) => {
      if (active) setFeedback(data.feedback)
    }).catch(() => {})
    return () => { active = false }
  }, [])
  useEffect(() => {
    let on = true
    const load = () => patientApi.getCoaching()
      .then(({ data }) => { if (on) setCoaching(data?.message || null) })
      .catch(() => {})
    load()
    const t = setInterval(load, 15000)
    return () => { on = false; clearInterval(t) }
  }, [])
  useEffect(() => {
    let active = true
    patientApi.lastSession().then(({ data }) => {
      if (active) setLastSession(data)
    }).catch(() => { if (active) setError('Could not load session history.') })
    return () => { active = false }
  }, [])

  useEffect(() => {
    let active = true
    setAI(null)
    patientApi.aiStatus().then(({ data }) => { if (active) setAI(data) }).catch(() => { if (active) setAI({ available: false, reason: 'Could not check AI availability. Check the backend terminal and retry.' }) })
    return () => { active = false }
  }, [aiCheck])

  function handleLogout() {
    clearPatientSession()
    navigate('/patient', { replace: true })
  }

  // ============================================
  // BROWSER EXERCISE DEMO
  // ============================================

  function handleOpenBrowserDemo() {
    navigate('/patient/exercise-demo')
  }

  // ============================================
  // LOADING SCREEN
  // ============================================

  if (!patient) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas font-sans">
        <p className="text-sm text-muted">
          Loading patient information...
        </p>
      </div>
    )
  }

  // ============================================
  // EXERCISE INFORMATION
  // ============================================

  const exerciseLabel =
    !patient.has_prescription ? 'Awaiting clinician prescription' : patient.exercise === 'shoulder_abduction'
      ? 'Shoulder Abduction'
      : 'Elbow Flexion'

  const steps =
    patient.exercise === 'shoulder_abduction'
      ? [
          'Stand straight with your arm at your side.',
          'Slowly raise your arm out to shoulder height.',
          'Hold for a moment, then lower it slowly.',
          'Repeat smoothly for the prescribed repetitions.',
        ]
      : [
          'Sit or stand with your arm relaxed at your side.',
          'Slowly bend your elbow toward your shoulder.',
          'Lower your arm slowly and fully.',
          'Repeat smoothly for the prescribed repetitions.',
        ]

  // ============================================
  // TOP NAVIGATION
  // ============================================

  const firstName = patient.name.split(' ')[0]
  const goal = feedback?.next_target_reps ?? patient.target_reps
  const practice = [
    ['elbow_flexion', 'Elbow', 'left', 'Left arm'], ['elbow_flexion', 'Elbow', 'right', 'Right arm'],
    ['shoulder_abduction', 'Shoulder', 'left', 'Left side'], ['shoulder_abduction', 'Shoulder', 'right', 'Right side'],
  ]

  return (
    <div className="min-h-screen bg-canvas font-sans text-ink">
      <header className="flex items-center justify-between border-b border-line bg-white px-5 py-4 sm:px-8">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-brand-400">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#0E1B2C" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M4 17 L10 8 L14 14 L20 5"/></svg>
          </div>
          <span className="font-display text-lg font-bold tracking-tight">KinetiQ</span>
        </div>
        <div className="flex items-center gap-4">
          <div className="hidden text-right sm:block">
            <p className="text-sm font-semibold">{patient.name}</p>
            <p className="text-xs text-muted">{patient.patient_id}</p>
          </div>
          <button type="button" onClick={handleLogout}
            className="h-10 rounded-xl border border-line-strong px-4 text-sm font-medium hover:bg-canvas">
            Sign out
          </button>
        </div>
      </header>

      <main className="mx-auto flex max-w-xl flex-col gap-4 px-5 py-8">
        <div>
          <p className="text-sm text-muted">{new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })}</p>
          <h1 className="mt-1 font-display text-[32px] font-semibold tracking-tight">Hi, {firstName}</h1>
        </div>

        {feedback && (
          <section className="rounded-3xl bg-ink p-5 text-white">
            <div className="flex items-center gap-3">
              <div className="flex h-9 w-9 items-center justify-center rounded-full bg-brand-400 text-xs font-bold text-ink">
                {feedback.physio_id?.slice(0, 2) || 'PT'}
              </div>
              <div>
                <p className="text-sm font-semibold">From your physiotherapist</p>
                {feedback.session?.date && (
                  <p className="text-xs text-ink-soft">On your session of {new Date(feedback.session.date).toLocaleDateString('en-GB', { day: 'numeric', month: 'long' })}</p>
                )}
              </div>
            </div>
            <p className="mb-4 mt-4 whitespace-pre-wrap text-[15px] leading-relaxed">{feedback.message}</p>
            {feedback.next_target_reps && (
              <p className="inline-block rounded-xl bg-brand-400 px-4 py-2.5 text-[15px] font-bold text-ink">
                Today's goal: {feedback.next_target_reps} reps
              </p>
            )}
          </section>
        )}

        {coaching && (
          <section className="rounded-3xl border border-line bg-white p-5">
            <p className="text-xs font-semibold uppercase tracking-wider text-muted">Coaching tip, approved by your physiotherapist</p>
            <p className="mt-2 whitespace-pre-wrap text-[15px] leading-relaxed text-ink">{coaching}</p>
          </section>
        )}

        <section className="flex flex-col gap-4 rounded-3xl border border-line bg-white p-5">
          <div className="flex items-center gap-4">
            <div className="flex h-14 w-14 flex-shrink-0 items-center justify-center rounded-2xl bg-brand-100">
              <svg width="30" height="30" viewBox="0 0 32 32" aria-hidden="true"><path d="M8 26 L8 16 Q8 10 14 10 L22 6" stroke="#0B7A6F" strokeWidth="3.5" fill="none" strokeLinecap="round" strokeLinejoin="round"/><circle cx="23" cy="6" r="3" fill="#0B7A6F"/></svg>
            </div>
            <div className="min-w-0">
              <p className="text-xs font-semibold uppercase tracking-wider text-muted">Today's prescription</p>
              <h2 className="font-display text-xl font-semibold">{exerciseLabel}</h2>
              <p className="text-[13px] text-muted">{patient.has_prescription ? `${goal ?? '—'} reps` : 'Your physiotherapist has not set an exercise yet'}</p>
            </div>
          </div>
          {patient.has_prescription && (
            <>
              <ol className="space-y-2 rounded-2xl bg-canvas p-4 text-sm">
                {steps.map((step, index) => (
                  <li key={index} className="flex gap-3"><span className="font-semibold text-brand-600">{index + 1}.</span><span>{step}</span></li>
                ))}
              </ol>
              <button type="button" disabled={!ai?.available} onClick={() => navigate('/patient/exercise-real')}
                className="h-14 rounded-2xl bg-brand-600 text-base font-bold text-white transition-colors hover:bg-brand-700 disabled:opacity-50">
                Start session
              </button>
            </>
          )}
        </section>

        {ai && !ai.available && (
          <div role="status" className="rounded-2xl border border-[#F2D39A] bg-warm-100 p-4 text-sm text-warm-800">
            <p className="font-semibold">Camera exercises are unavailable right now.</p>
            <p className="mt-1">{ai.reason}</p>
            <button type="button" onClick={() => setAiCheck(n => n + 1)}
              className="mt-3 h-10 rounded-xl bg-ink px-4 font-semibold text-white">Retry AI runtime check</button>
          </div>
        )}

        <section>
          <h2 className="mb-1 text-[15px] font-semibold">Free practice</h2>
          <p className="mb-3 text-[13px] text-muted">Saved for your physiotherapist to review. Stop if you feel pain.</p>
          <div className="grid grid-cols-2 gap-2.5">
            {practice.map(([exercise, label, side, sub]) => (
              <button key={exercise + side} type="button" disabled={!ai?.available}
                onClick={() => navigate(`/patient/exercise-real?exercise=${exercise}&side=${side}`)}
                className="min-h-[64px] rounded-2xl border border-line bg-white px-4 py-3 text-left transition-colors hover:border-brand-400 disabled:opacity-50">
                <span className="block text-sm font-semibold">{label}</span>
                <span className="block text-xs text-muted">{sub}</span>
              </button>
            ))}
          </div>
        </section>

        {lastSession?.date && (
          <section className="flex justify-between rounded-2xl border border-line bg-white px-5 py-4">
            <div><p className="text-xs text-muted">Last session</p><p className="font-semibold">{lastSession.total_reps} reps</p></div>
            <div><p className="text-xs text-muted">Range</p><p className="font-semibold">{lastSession.mean_rom != null ? `${Number(lastSession.mean_rom).toFixed(0)}°` : '—'}</p></div>
            <div><p className="text-xs text-muted">Date</p><p className="font-semibold">{new Date(lastSession.date).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}</p></div>
          </section>
        )}

        {error && (
          <div role="alert" className="rounded-2xl border border-[#F3B8A5] bg-alert-100 p-4 text-sm text-alert-800">{error}</div>
        )}

        <button type="button" onClick={handleOpenBrowserDemo} disabled={!patient.has_prescription}
          className="mt-2 text-sm font-semibold text-brand-600 hover:text-brand-700 disabled:opacity-50">
          Open the browser simulation demo (no real analysis)
        </button>
        <DeviceStoragePanel owner={patientOwner()} onFlush={sync.flushNow} version={sync.version} />
        <p className="text-center text-xs text-muted">
          <Link to="/patient/live-test" className="font-semibold text-brand-600 hover:text-brand-700">Test the live connection</Link>
          {' '}(sends a recorded demo exercise to your physio’s live view)
        </p>
      </main>
    </div>
  )
}
