import { useEffect, useState } from 'react'
import { useParams, useNavigate } from 'react-router-dom'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, ReferenceLine, BarChart, Bar
} from 'recharts'
import { api } from '../api'
import PatientExerciseHistory from '../components/PatientExerciseHistory'
import AdherenceCalendar from '../components/AdherenceCalendar'
import SkeletonReplay from '../components/SkeletonReplay'
import AgentInsights from '../components/AgentInsights'

const COLORS = { good: '#0B7A6F', warn: '#D97706', bad: '#DC2626' }

function qualityColor(score) {
  if (score == null) return '#64748b'
  return score >= 80 ? COLORS.good : score >= 60 ? COLORS.warn : COLORS.bad
}

function FaultBadge({ fault }) {
  const map = {
    'Incomplete flexion': 'bg-warm-100 text-warm-800 border-[#F2D39A]',
    'Too fast': 'bg-[#DDE7F7] text-[#1D3F7A] border-[#B9CCEC]',
    'Keep shoulders level': 'bg-alert-100 text-[#B42318] border-[#F3B8A5]',
    'Keep your back straight': 'bg-purple-950 text-purple-300 border-purple-800',
  }
  const style = map[fault] || 'bg-canvas text-[#2B3747] border-line-strong'
  return (
    <span className={`inline-block border rounded-full px-2 py-0.5 text-xs mr-1 mb-1 ${style}`}>{fault}</span>
  )
}

const CustomTooltip = ({ active, payload, label }) => {
  if (!active || !payload?.length) return null
  return (
    <div className="bg-canvas border border-line-strong rounded-lg px-3 py-2 text-xs">
      <p className="text-[#46515F] mb-1">{label}</p>
      {payload.map(p => (
        <p key={p.name} style={{ color: p.color }}>
          {p.name}: {Number.isInteger(p.value) ? p.value : p.value?.toFixed(1)}{p.name.includes('ROM') ? '°' : p.name.includes('Quality') ? '%' : ''}
        </p>
      ))}
    </div>
  )
}

function ChartCard({ title, subtitle, children, height = 200 }) {
  return (
    <div className="bg-white border border-line rounded-2xl p-6">
      <h2 className="text-sm font-medium text-ink">{title}</h2>
      {subtitle && <p className="text-xs text-muted mt-1">{subtitle}</p>}
      <div className="mt-5" style={{ height }}>{children}</div>
    </div>
  )
}

function SessionTypeBadge({ session }) {
  return session.practice
    ? <span className="inline-block rounded-full border border-[#F2D39A] bg-warm-100 px-2 py-0.5 text-[11px] text-warm-800">Practice</span>
    : <span className="inline-block rounded-full border border-[#B9CCEC] bg-[#DDE7F7] px-2 py-0.5 text-[11px] text-[#1D3F7A]">Prescribed</span>
}

function FeedbackPanel({ session, onSaved }) {
  const [items, setItems] = useState([])
  const [message, setMessage] = useState('')
  const [nextReps, setNextReps] = useState('')
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    let on = true
    api.getFeedback(session.id).then(r => { if (on) setItems(r.data) }).catch(() => {})
    return () => { on = false }
  }, [session.id])

  async function submit(e) {
    e.preventDefault()
    setError('')
    if (!message.trim()) { setError('Write a short note for the patient.'); return }
    const reps = nextReps === '' ? null : Number(nextReps)
    if (reps !== null && (!Number.isInteger(reps) || reps < 1 || reps > 50)) {
      setError('Reps for next session must be a whole number from 1 to 50.'); return
    }
    setSaving(true)
    try {
      const { data } = await api.addFeedback(session.id, { message: message.trim(), next_target_reps: reps })
      setItems([data, ...items])
      setMessage(''); setNextReps('')
      onSaved?.(data)
    } catch (err) {
      setError(typeof err.response?.data?.detail === 'string' ? err.response.data.detail : 'Could not save feedback.')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="bg-white border border-line rounded-2xl p-6">
      <h2 className="text-sm font-medium text-ink">Feedback for the patient</h2>
      <p className="text-xs text-muted mt-1">The patient sees your latest note on their home screen the next time they log in.</p>

      <form onSubmit={submit} className="mt-4 space-y-3">
        <textarea value={message} onChange={e => setMessage(e.target.value)} rows={3} maxLength={1000}
          placeholder="e.g. Good control on the way down. Slow the lift a little and keep your shoulders level."
          className="w-full bg-canvas border border-line-strong text-ink rounded-lg px-3 py-2.5 text-sm placeholder-[#8A93A0] focus:outline-none focus:border-brand-600" />
        <div className="flex items-end gap-3 flex-wrap">
          <div>
            <label className="text-[#46515F] text-xs mb-1 block">Reps for next session (optional)</label>
            <input type="number" min={1} max={50} value={nextReps} onChange={e => setNextReps(e.target.value)}
              placeholder={String(session.total_reps ?? '')}
              className="w-40 bg-canvas border border-line-strong text-ink rounded-lg px-3 py-2 text-sm focus:outline-none focus:border-brand-600" />
          </div>
          <button type="submit" disabled={saving}
            className="bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-medium rounded-lg px-5 py-2">
            {saving ? 'Sending…' : 'Send feedback'}
          </button>
        </div>
        <p className="text-xs text-muted">Setting reps also updates this patient's prescription for {session.exercise?.replaceAll('_', ' ')}.</p>
        {error && <p role="alert" className="text-sm text-[#B42318]">{error}</p>}
      </form>

      {items.length > 0 && (
        <div className="mt-5 space-y-3 border-t border-line pt-4">
          {items.map(f => (
            <div key={f.id} className="rounded-lg bg-canvas px-4 py-3">
              <p className="text-sm text-ink whitespace-pre-wrap">{f.message}</p>
              <p className="mt-1 text-xs text-muted">
                {f.physio_id} · {f.created_at ? new Date(f.created_at + (f.created_at.endsWith('Z') ? '' : 'Z')).toLocaleString('en-GB', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : ''}
                {f.next_target_reps ? ` · next session: ${f.next_target_reps} reps` : ''}
              </p>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}

export default function PatientDetail() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [patient, setPatient] = useState(null)
  const [sessions, setSessions] = useState([])
  const [selectedSession, setSelectedSession] = useState(null)
  const [reps, setReps] = useState([])
  const [presc, setPresc] = useState({ exercise: 'elbow_flexion', target_reps: 10, target_rom: 100 })
  const [prescError, setPrescError] = useState('')
  const [prescSaved, setPrescSaved] = useState(false)
  const [tab, setTab] = useState('history')
  const [faultCounts, setFaultCounts] = useState([])

  useEffect(() => {
    api.getPatients().then(r => {
      const p = r.data.find(x => String(x.id) === String(id))
      setPatient(p)
      if (p?.prescription) setPresc(p.prescription)
    })
    api.getSessions(id).then(r => {
      setSessions(r.data)
      if (r.data.length > 0) selectSession(r.data[0])
    })
    api.getFaultCounts(id).then(r => setFaultCounts(r.data)).catch(() => {})
  }, [id])

  function handleFeedbackSaved(feedback) {
    setSessions(list => list.map(s => s.id === feedback.session_id ? { ...s, feedback_count: (s.feedback_count || 0) + 1 } : s))
    if (feedback.next_target_reps) {
      const exercise = selectedSession?.exercise || presc.exercise
      setPresc(p => ({ ...p, exercise, target_reps: feedback.next_target_reps }))
    }
  }

  async function selectSession(s) {
    setSelectedSession(s)
    const r = await api.getReps(s.id)
    setReps(r.data)
  }

  async function savePresc() {
    setPrescError('')
    try {
      await api.setPrescription({ patient_id: Number(id), ...presc })
      setPrescSaved(true)
      setTimeout(() => setPrescSaved(false), 2000)
    } catch (error) {
      setPrescError(typeof error.response?.data?.detail === 'string' ? error.response.data.detail : 'Could not save. Use 1–50 repetitions and a ROM between 0 and 180 degrees.')
    }
  }

  const chartData = [...sessions].reverse().map((s, i) => ({
    session: `S${i + 1}`,
    date: new Date(s.date).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' }),
    'Mean ROM': s.mean_rom,
    'Quality': s.mean_quality,
    'Reps': s.total_reps,
  }))

  if (!patient) return <div className="p-8 text-muted text-sm">Loading patient…</div>

  const best = sessions.reduce((m, s) => (s.mean_rom != null && s.mean_rom > m ? s.mean_rom : m), 0)
  return (
    <div className="mx-auto max-w-[1344px] px-6 py-9 md:px-12">
      <button onClick={() => navigate('/patients')}
        className="mb-6 flex items-center gap-2 text-sm font-semibold text-brand-600 transition-colors hover:text-brand-700">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
          <polyline points="15,18 9,12 15,6"/>
        </svg>
        All patients
      </button>

      <header className="mb-6 flex flex-wrap items-center justify-between gap-6 rounded-[28px] bg-ink p-8 text-white">
        <div className="flex flex-wrap items-center gap-5">
          <div className="flex h-[72px] w-[72px] items-center justify-center rounded-[22px] bg-brand-400 font-display text-[28px] font-bold text-ink">
            {patient.name.split(' ').map(w => w[0]).join('').slice(0,2).toUpperCase()}
          </div>
          <div>
            <h1 className="font-display text-[32px] font-semibold tracking-tight">{patient.name}</h1>
            <p className="mb-3 mt-1 text-sm text-ink-soft">{patient.patient_id || `Record #${patient.id}`} · {patient.notes || 'No clinical notes'}</p>
            <div className="flex flex-wrap gap-2 text-[13px]">
              <span className="rounded-full bg-ink-2 px-3 py-1.5 capitalize">{presc.exercise?.replace('_', ' ')}</span>
              <span className="rounded-full bg-ink-2 px-3 py-1.5">Target {presc.target_reps} reps{presc.target_rom ? ` · ${presc.target_rom}°` : ''}</span>
            </div>
          </div>
        </div>
        <div className="flex flex-wrap gap-8">
          <div><p className="text-[13px] text-ink-soft">Best ROM</p><p className="font-display text-[34px] font-semibold text-brand-300">{best ? `${best.toFixed(0)}°` : '—'}</p></div>
          <div><p className="text-[13px] text-ink-soft">Latest ROM</p><p className="font-display text-[34px] font-semibold">{sessions[0]?.mean_rom != null ? `${sessions[0].mean_rom.toFixed(0)}°` : '—'}</p></div>
          <div><p className="text-[13px] text-ink-soft">Sessions</p><p className="font-display text-[34px] font-semibold">{sessions.length}</p></div>
        </div>
      </header>

      <div role="tablist" aria-label="Patient views" className="mb-6 flex w-fit max-w-full flex-wrap gap-1.5 rounded-2xl border border-line bg-white p-1.5">
        {[['history', 'Exercise history'], ['progress', 'Progress'], ['reps', 'Session & feedback'], ['prescription', 'Prescription']].map(([t, label]) => (
          <button key={t} onClick={() => setTab(t)}
            role="tab" aria-selected={tab === t}
            className={`h-10 rounded-xl px-[18px] text-sm font-medium transition-colors ${
              tab === t ? 'bg-ink font-semibold text-white' : 'text-[#3D4855] hover:text-ink'
            }`}>
            {label}
          </button>
        ))}
      </div>

      {tab === 'history' && <PatientExerciseHistory patientId={id} />}

      {tab === 'progress' && (
        <div className="space-y-6">
          {sessions.length === 0 ? (
            <div className="bg-white border border-line rounded-2xl p-12 text-center text-muted text-sm">
              No sessions recorded yet.
            </div>
          ) : (
            <>
              <div className="bg-white border border-line rounded-2xl p-6">
                <h2 className="text-sm font-medium text-ink mb-1">Adherence, last 5 weeks</h2>
                <p className="mb-5 text-xs text-muted">One square per day. Hover a square for the sessions on that day.</p>
                <AdherenceCalendar sessions={sessions.filter(s => !s.practice)} targetReps={presc.target_reps} />
              </div>
              <div className="bg-white border border-line rounded-2xl p-6">
                <h2 className="text-sm font-medium text-ink mb-5">Range of motion over sessions</h2>
                <div style={{ height: 220 }}>
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData} margin={{ top: 5, right: 10, bottom: 5, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E3E6DF" />
                      <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} />
                      <YAxis tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false}
                        tickFormatter={v => `${v}°`} domain={['auto', 'auto']} />
                      <Tooltip content={<CustomTooltip />} />
                      {presc.target_rom && (
                        <ReferenceLine y={presc.target_rom} stroke="#0E1B2C" strokeDasharray="4 4"
                          label={{ value: 'Target', position: 'insideTopRight', fontSize: 10, fill: '#0E1B2C' }} />
                      )}
                      <Line type="monotone" dataKey="Mean ROM" stroke="#0B7A6F" strokeWidth={2}
                        dot={{ fill: '#0B7A6F', r: 3 }} activeDot={{ r: 5 }} />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>

              <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
                <ChartCard title="Repetitions per session" subtitle={presc.target_reps ? `Dashed line = current target (${presc.target_reps} reps)` : undefined}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={chartData} margin={{ top: 5, right: 10, bottom: 5, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E3E6DF" />
                      <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} />
                      <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} />
                      <Tooltip content={<CustomTooltip />} />
                      {presc.target_reps && <ReferenceLine y={presc.target_reps} stroke="#0E1B2C" strokeDasharray="4 4" />}
                      <Bar dataKey="Reps" fill="#14B8A6" radius={[3, 3, 0, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </ChartCard>

                <ChartCard title="Movement quality over sessions" subtitle="Mean quality score per session (0–100%)">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={chartData} margin={{ top: 5, right: 10, bottom: 5, left: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E3E6DF" />
                      <XAxis dataKey="date" tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} />
                      <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} tickFormatter={v => `${v}%`} />
                      <Tooltip content={<CustomTooltip />} />
                      <Line type="monotone" dataKey="Quality" stroke="#D97706" strokeWidth={2} dot={{ fill: '#D97706', r: 3 }} connectNulls />
                    </LineChart>
                  </ResponsiveContainer>
                </ChartCard>
              </div>

              {faultCounts.length > 0 && (
                <ChartCard title="Most common form faults" subtitle="Number of reps flagged with each fault, across all sessions" height={Math.max(120, faultCounts.length * 36)}>
                  <ResponsiveContainer width="100%" height="100%">
                    <BarChart data={faultCounts} layout="vertical" margin={{ top: 0, right: 20, bottom: 0, left: 10 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#E3E6DF" horizontal={false} />
                      <XAxis type="number" allowDecimals={false} tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} />
                      <YAxis type="category" dataKey="fault" width={170} tick={{ fontSize: 11, fill: '#2B3747' }} axisLine={false} tickLine={false} />
                      <Tooltip cursor={{ fill: '#E3E6DF' }} contentStyle={{ background: '#FFFFFF', border: '1px solid #334155', borderRadius: 8, fontSize: 12 }} />
                      <Bar dataKey="count" name="Reps" fill="#DC2626" radius={[0, 3, 3, 0]} />
                    </BarChart>
                  </ResponsiveContainer>
                </ChartCard>
              )}

              <div className="bg-white border border-line rounded-2xl overflow-hidden">
                <div className="px-6 py-4 border-b border-line">
                  <h2 className="text-sm font-medium text-ink">Session history</h2>
                  <p className="mt-2 text-xs text-warm-800">Research measurements are not clinically validated. Older records have unverified provenance.</p>
                </div>
                <table className="w-full">
                  <thead>
                    <tr className="border-b border-line">
                      {['Date', 'Exercise', 'Type', 'Reps', 'Mean ROM', 'Quality', 'Feedback'].map(h => (
                        <th key={h} className="text-left text-xs text-muted font-medium px-6 py-3">{h}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {sessions.map(s => (
                      <tr key={s.id} onClick={() => { selectSession(s); setTab('reps') }}
                        className={`cursor-pointer hover:bg-canvas transition-colors border-b border-line last:border-0 ${selectedSession?.id === s.id ? 'bg-brand-50' : ''}`}>
                        <td className="px-6 py-3 text-sm text-[#2B3747]">
                          {new Date(s.date).toLocaleDateString('en-GB', {day:'numeric',month:'short',year:'numeric'})}
                        </td>
                        <td className="px-6 py-3 text-sm text-[#46515F] capitalize">{s.exercise?.replaceAll('_',' ')}<span className="block text-xs text-muted">{s.side || ''} · {s.measurement_source === 'research_pipeline' ? 'Research AI' : 'Legacy / unverified'}</span></td>
                        <td className="px-6 py-3"><SessionTypeBadge session={s} /></td>
                        <td className="px-6 py-3 text-sm text-[#2B3747]">{s.total_reps}</td>
                        <td className="px-6 py-3 text-sm text-[#2B3747]">{s.mean_rom?.toFixed(1)}°</td>
                        <td className="px-6 py-3">
                          {s.mean_quality != null
                            ? <span className="text-sm font-semibold" style={{ color: qualityColor(s.mean_quality) }}>{s.mean_quality.toFixed(0)}%</span>
                            : <span className="text-muted text-xs">—</span>}
                        </td>
                        <td className="px-6 py-3 text-xs">
                          {s.feedback_count > 0
                            ? <span className="text-brand-600">✓ Given</span>
                            : <span className="text-muted">Not yet</span>}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}

      {tab === 'reps' && (
        <div className="space-y-5">
          {!selectedSession ? (
            <div className="bg-white border border-line rounded-2xl p-12 text-center text-muted text-sm">
              Select a session from the Progress tab.
            </div>
          ) : (
            <>
              <div className="flex items-center gap-3">
                <p className="text-[#46515F] text-sm">Session:</p>
                <select value={selectedSession.id}
                  onChange={e => selectSession(sessions.find(s => s.id === Number(e.target.value)))}
                  className="bg-white border border-line-strong text-ink text-sm rounded-lg px-3 py-1.5 focus:outline-none focus:border-brand-600">
                  {sessions.map(s => (
                    <option key={s.id} value={s.id}>
                      {new Date(s.date).toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric'})} — {s.total_reps} reps{s.practice ? ' (practice)' : ''}
                    </option>
                  ))}
                </select>
              </div>

              <FeedbackPanel key={`fb-${selectedSession.id}`} session={selectedSession} onSaved={handleFeedbackSaved} />

              {/* Practice sessions are never sent to the agents, so they have no insights. */}
              {!selectedSession.practice && (
                <AgentInsights key={`ai-${selectedSession.id}`} sessionId={selectedSession.id} />
              )}

              {reps.length > 0 && (
                <div className="bg-white border border-line rounded-2xl p-6">
                  <h2 className="text-sm font-medium text-ink mb-5">ROM per rep</h2>
                  <div style={{ height: 160 }}>
                    <ResponsiveContainer width="100%" height="100%">
                      <BarChart data={reps} margin={{ top: 5, right: 10, bottom: 5, left: 0 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#E3E6DF" />
                        <XAxis dataKey="rep_number" tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} />
                        <YAxis tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false} tickFormatter={v => `${v}°`} />
                        <Tooltip content={<CustomTooltip />} />
                        {presc.target_rom && (
                          <ReferenceLine y={presc.target_rom} stroke="#0E1B2C" strokeDasharray="4 4" />
                        )}
                        <Bar dataKey="rom" name="ROM" fill="#0B7A6F" radius={[3, 3, 0, 0]} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                </div>
              )}

              <div className="bg-white border border-line rounded-2xl overflow-hidden">
                <div className="px-6 py-4 border-b border-line">
                  <h2 className="text-sm font-medium text-ink">Rep breakdown</h2>
                </div>
                {reps.length === 0 ? (
                  <p className="text-muted text-sm text-center py-10">No rep data for this session.</p>
                ) : (
                  <table className="w-full">
                    <thead>
                      <tr className="border-b border-line">
                        {['Rep', 'Max angle', 'Min angle', 'ROM', 'Duration', 'Quality', 'Faults'].map(h => (
                          <th key={h} className="text-left text-xs text-muted font-medium px-5 py-3">{h}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {reps.map(r => (
                        <tr key={r.rep_number} className="border-b border-line last:border-0">
                          <td className="px-5 py-3 text-sm text-[#46515F] font-mono">{r.rep_number}</td>
                          <td className="px-5 py-3 text-sm text-[#2B3747]">{r.max_angle?.toFixed(1)}°</td>
                          <td className="px-5 py-3 text-sm text-[#2B3747]">{r.min_angle?.toFixed(1)}°</td>
                          <td className="px-5 py-3 text-sm font-semibold"
                            style={{ color: r.rom >= (presc.target_rom || 80) ? COLORS.good : COLORS.warn }}>
                            {r.rom?.toFixed(1)}°
                          </td>
                          <td className="px-5 py-3 text-sm text-[#46515F]">{r.duration_s?.toFixed(1)}s</td>
                          <td className="px-5 py-3">
                            {r.quality_score != null
                              ? <span className="text-sm font-semibold" style={{ color: qualityColor(r.quality_score) }}>{r.quality_score.toFixed(0)}%</span>
                              : <span className="text-muted text-xs">—</span>}
                          </td>
                          <td className="px-5 py-3">
                            {r.faults?.length > 0
                              ? r.faults.map(f => <FaultBadge key={f} fault={f} />)
                              : <span className="text-brand-600 text-xs">Clean</span>}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </div>
              <div className="bg-white border border-line rounded-2xl p-6">
                <h2 className="text-sm font-medium text-ink mb-4">Skeleton replay</h2>
                <SkeletonReplay sessionId={selectedSession.id} />
              </div>
            </>
          )}
        </div>
      )}

      {prescError && <p role="alert" className="text-[#B42318]">{prescError}</p>}
      {tab === 'prescription' && (
        <div className="max-w-md">
          <div className="bg-white border border-line rounded-2xl p-6 space-y-5">
            <h2 className="text-sm font-medium text-ink">Exercise prescription</h2>
            <div>
              <label className="text-[#46515F] text-xs mb-1 block">Exercise</label>
              <select value={presc.exercise} onChange={e => setPresc({...presc, exercise: e.target.value})}
                className="w-full bg-canvas border border-line-strong text-ink rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:border-brand-600">
                <option value="elbow_flexion">Elbow flexion</option>
                <option value="shoulder_abduction">Shoulder abduction</option>
              </select>
            </div>
            <div>
              <label className="text-[#46515F] text-xs mb-1 block">Target reps per session</label>
              <input type="number" min={1} max={50} value={presc.target_reps}
                onChange={e => setPresc({...presc, target_reps: Number(e.target.value)})}
                className="w-full bg-canvas border border-line-strong text-ink rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:border-brand-600" />
            </div>
            <div>
              <label className="text-[#46515F] text-xs mb-1 block">Target ROM (degrees)</label>
              <input type="number" min={10} max={180} value={presc.target_rom}
                onChange={e => setPresc({...presc, target_rom: Number(e.target.value)})}
                className="w-full bg-canvas border border-line-strong text-ink rounded-lg px-3 py-2.5 text-sm focus:outline-none focus:border-brand-600" />
              <p className="text-muted text-xs mt-1">Shown as a reference line on ROM charts</p>
            </div>
            <button onClick={savePresc}
              className={`w-full py-2.5 rounded-lg text-sm font-medium transition-colors ${
                prescSaved ? 'bg-brand-700 text-white' : 'bg-brand-600 hover:bg-brand-700 text-white'
              }`}>
              {prescSaved ? 'Saved' : 'Save prescription'}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}