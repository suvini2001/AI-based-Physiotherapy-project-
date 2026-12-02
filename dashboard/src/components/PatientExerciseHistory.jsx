import { useEffect, useMemo, useState } from 'react'
import {
  LineChart, Line, BarChart, Bar, ComposedChart, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, ReferenceLine, Legend,
} from 'recharts'
import { api } from '../api'

const GOOD = '#34d399', WARN = '#fbbf24', BAD = '#f87171', BLUE = '#3b82f6'
const RANGES = [
  { value: '', label: 'All time' },
  { value: '7', label: 'Last 7 days' },
  { value: '30', label: 'Last 30 days' },
  { value: '90', label: 'Last 90 days' },
]

const pretty = (s) => (s ? s.replaceAll('_', ' ') : '—')
const qualityColor = (q) => (q == null ? '#64748b' : q >= 80 ? GOOD : q >= 60 ? WARN : BAD)

function fmtDate(iso, withTime = false) {
  const d = new Date(iso)
  if (!iso || Number.isNaN(d.getTime())) return '—'
  return d.toLocaleDateString('en-GB', {
    day: 'numeric', month: 'short', ...(withTime ? { year: 'numeric', hour: '2-digit', minute: '2-digit' } : {}),
  })
}

function Kpi({ label, value, unit = '', color = 'text-white' }) {
  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl px-4 py-3">
      <p className={`text-xl font-bold ${color}`}>{value == null ? '—' : `${value}${unit}`}</p>
      <p className="text-slate-500 text-xs mt-0.5">{label}</p>
    </div>
  )
}

function Card({ title, note, children }) {
  return (
    <div className="bg-slate-900 border border-slate-800 rounded-xl p-6">
      <h3 className="text-sm font-medium text-white">{title}</h3>
      {note && <p className="text-xs text-slate-500 mt-1">{note}</p>}
      <div className="mt-4">{children}</div>
    </div>
  )
}

function ChartTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null
  return (
    <div className="bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-xs">
      <p className="text-slate-400 mb-1">{label}</p>
      {payload.map((p) => (
        <p key={p.name} style={{ color: p.color || p.fill }}>
          {p.name}: {typeof p.value === 'number' ? p.value.toFixed(1) : p.value}
        </p>
      ))}
    </div>
  )
}

const axis = { tick: { fontSize: 11, fill: '#64748b' }, axisLine: false, tickLine: false }

function RepTable({ session }) {
  if (!session.reps.length) {
    return <p className="text-slate-600 text-sm py-4 px-6">No rep data stored for this session.</p>
  }
  const rows = session.reps.map((r) => ({ rep: r.rep_number, ROM: r.rom, Quality: r.quality_score }))
  return (
    <div className="px-6 py-5 space-y-5 bg-slate-950/40">
      <div style={{ height: 150 }}>
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={rows} margin={{ top: 5, right: 10, bottom: 5, left: 0 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
            <XAxis dataKey="rep" {...axis} label={{ value: 'rep', position: 'insideBottomRight', fontSize: 10, fill: '#64748b' }} />
            <YAxis {...axis} />
            <Tooltip content={<ChartTooltip />} />
            <Legend wrapperStyle={{ fontSize: 11 }} />
            {session.target_rom && <ReferenceLine y={session.target_rom} stroke={BLUE} strokeDasharray="4 4" />}
            <Bar dataKey="ROM" name="ROM (°)" fill={GOOD} radius={[3, 3, 0, 0]} />
            <Bar dataKey="Quality" name="Quality (%)" fill={BLUE} radius={[3, 3, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full">
          <thead>
            <tr className="border-b border-slate-800">
              {['Rep', 'Max angle', 'Min angle', 'ROM', 'Duration', 'Quality', 'Faults'].map((h) => (
                <th key={h} className="text-left text-xs text-slate-500 font-medium px-3 py-2">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {session.reps.map((r) => (
              <tr key={r.rep_number} className="border-b border-slate-800/60 last:border-0">
                <td className="px-3 py-2 text-sm text-slate-400 font-mono">{r.rep_number}</td>
                <td className="px-3 py-2 text-sm text-slate-300">{r.max_angle?.toFixed(1)}°</td>
                <td className="px-3 py-2 text-sm text-slate-300">{r.min_angle?.toFixed(1)}°</td>
                <td className="px-3 py-2 text-sm font-semibold"
                  style={{ color: session.target_rom && r.rom < session.target_rom ? WARN : GOOD }}>
                  {r.rom?.toFixed(1)}°
                </td>
                <td className="px-3 py-2 text-sm text-slate-400">{r.duration_s?.toFixed(1)}s</td>
                <td className="px-3 py-2 text-sm font-semibold" style={{ color: qualityColor(r.quality_score) }}>
                  {r.quality_score != null ? `${r.quality_score.toFixed(0)}%` : '—'}
                </td>
                <td className="px-3 py-2">
                  {r.faults.length
                    ? r.faults.map((f) => (
                      <span key={f} className="inline-block border rounded-full px-2 py-0.5 text-xs mr-1 bg-amber-950 text-amber-300 border-amber-800">{f}</span>
                    ))
                    : <span className="text-emerald-500 text-xs">Clean</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}

export default function PatientExerciseHistory({ patientId }) {
  const [exercise, setExercise] = useState('')
  const [days, setDays] = useState('')
  const [result, setResult] = useState({ key: '', data: null, error: '' })
  const [open, setOpen] = useState(null)

  const requestKey = `${patientId}|${exercise}|${days}`
  useEffect(() => {
    let live = true
    api.getExerciseHistory(patientId, { exercise, days })
      .then((r) => { if (live) setResult({ key: requestKey, data: r.data, error: '' }) })
      .catch((e) => {
        if (!live) return
        const detail = e.response?.data?.detail
        setResult((prev) => ({ key: requestKey, data: prev.data, error: typeof detail === 'string' ? detail : 'Could not load exercise history.' }))
      })
    return () => { live = false }
  }, [patientId, exercise, days, requestKey])

  const { data, error } = result
  const loading = result.key !== requestKey

  // Oldest → newest for charts. Same-day sessions get a (2), (3) suffix so every x label is unique.
  const trend = useMemo(() => {
    if (!data) return []
    const seen = {}
    return [...data.sessions].reverse().map((s) => {
      const base = fmtDate(s.date)
      seen[base] = (seen[base] || 0) + 1
      return {
        label: seen[base] > 1 ? `${base} (${seen[base]})` : base,
        ROM: s.mean_rom, Quality: s.mean_quality, Reps: s.total_reps, Target: s.target_reps,
      }
    })
  }, [data])

  if (!data && loading) return <p className="text-slate-500 text-sm">Loading exercise history…</p>
  if (error && !data) return <p role="alert" className="text-red-400 text-sm">{error}</p>
  if (!data) return null

  const { summary, sessions, prescription } = data
  const targetRom = prescription?.target_rom
  const faults = summary.top_faults.map((f) => ({ name: f.fault, Count: f.count }))
  const noSessionsEver = summary.total_sessions === 0 && !exercise && !days

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <select value={exercise} onChange={(e) => setExercise(e.target.value)} aria-label="Filter by exercise"
          className="bg-slate-900 border border-slate-700 text-white text-sm rounded-lg px-3 py-1.5 focus:outline-none focus:border-blue-500 capitalize">
          <option value="">All exercises</option>
          {summary.exercises.map((x) => <option key={x} value={x}>{pretty(x)}</option>)}
        </select>
        <select value={days} onChange={(e) => setDays(e.target.value)} aria-label="Filter by date range"
          className="bg-slate-900 border border-slate-700 text-white text-sm rounded-lg px-3 py-1.5 focus:outline-none focus:border-blue-500">
          {RANGES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
        </select>
        {loading && <span className="text-xs text-slate-500">Updating…</span>}
        {error && <span role="alert" className="text-xs text-red-400">{error}</span>}
      </div>

      {noSessionsEver ? (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-12 text-center text-slate-600 text-sm">
          This patient has not completed any exercise sessions yet.
        </div>
      ) : summary.total_sessions === 0 ? (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-12 text-center text-slate-600 text-sm">
          No sessions match these filters.
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-7 gap-3">
            <Kpi label="sessions" value={summary.total_sessions} />
            <Kpi label="total reps" value={summary.total_reps} />
            <Kpi label="mean ROM" value={summary.mean_rom} unit="°" color="text-emerald-400" />
            <Kpi label="best rep ROM" value={summary.best_rom != null ? Math.round(summary.best_rom) : null} unit="°" color="text-emerald-400" />
            <Kpi label="mean quality" value={summary.mean_quality} unit="%" color="text-blue-400" />
            <Kpi label="clean reps" value={summary.clean_rep_pct} unit="%" color="text-blue-400" />
            <Kpi label="sessions hitting rep target" value={summary.adherence_pct} unit="%" color="text-amber-400" />
          </div>
          <p className="text-xs text-slate-500">
            {fmtDate(summary.first_session, true)} → {fmtDate(summary.last_session, true)}
          </p>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
            <Card title="ROM and quality per session" note="Dashed line = prescribed target ROM">
              <div style={{ height: 230 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={trend} margin={{ top: 5, right: 10, bottom: 5, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="label" {...axis} />
                    <YAxis yAxisId="rom" {...axis} tickFormatter={(v) => `${v}°`} domain={['auto', 'auto']} />
                    <YAxis yAxisId="q" orientation="right" {...axis} domain={[0, 100]} tickFormatter={(v) => `${v}%`} />
                    <Tooltip content={<ChartTooltip />} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    {targetRom && <ReferenceLine yAxisId="rom" y={targetRom} stroke={BLUE} strokeDasharray="4 4" />}
                    <Line yAxisId="rom" type="monotone" dataKey="ROM" name="Mean ROM (°)" stroke={GOOD} strokeWidth={2} dot={{ r: 3 }} connectNulls />
                    <Line yAxisId="q" type="monotone" dataKey="Quality" name="Quality (%)" stroke={WARN} strokeWidth={2} dot={{ r: 3 }} connectNulls />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </Card>

            <Card title="Reps completed per session" note="Compared with the rep target of each session">
              <div style={{ height: 230 }}>
                <ResponsiveContainer width="100%" height="100%">
                  <ComposedChart data={trend} margin={{ top: 5, right: 10, bottom: 5, left: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                    <XAxis dataKey="label" {...axis} />
                    <YAxis {...axis} allowDecimals={false} />
                    <Tooltip content={<ChartTooltip />} />
                    <Legend wrapperStyle={{ fontSize: 11 }} />
                    <Bar dataKey="Reps" name="Reps done" fill={GOOD} radius={[3, 3, 0, 0]} />
                    <Line dataKey="Target" name="Target reps" stroke={BLUE} />
                  </ComposedChart>
                </ResponsiveContainer>
              </div>
            </Card>
          </div>

          <Card title="Most common form faults" note="Number of reps flagged, across the filtered sessions">
            {faults.length === 0 ? (
              <p className="text-emerald-500 text-sm">No form faults recorded.</p>
            ) : (
              <div style={{ height: Math.max(120, faults.length * 34) }}>
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={faults} layout="vertical" margin={{ top: 0, right: 20, bottom: 0, left: 10 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" horizontal={false} />
                    <XAxis type="number" {...axis} allowDecimals={false} />
                    <YAxis type="category" dataKey="name" width={170} {...axis} />
                    <Tooltip content={<ChartTooltip />} />
                    <Bar dataKey="Count" name="Reps flagged" fill={WARN} radius={[0, 3, 3, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            )}
          </Card>

          <div className="bg-slate-900 border border-slate-800 rounded-xl overflow-hidden">
            <div className="px-6 py-4 border-b border-slate-800">
              <h3 className="text-sm font-medium text-white">Every session — click a row to see each repetition</h3>
              <p className="mt-2 text-xs text-amber-300">Research measurements are not clinically validated. Legacy records have unverified provenance.</p>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="border-b border-slate-800">
                    {['Date', 'Exercise', 'Reps', 'Mean ROM', 'Quality', 'Faulty reps', 'Target met'].map((h) => (
                      <th key={h} className="text-left text-xs text-slate-500 font-medium px-6 py-3">{h}</th>
                    ))}
                  </tr>
                </thead>
                {sessions.map((s) => (
                  <tbody key={s.id} className="border-b border-slate-800 last:border-0">
                    <tr onClick={() => setOpen(open === s.id ? null : s.id)}
                      className={`cursor-pointer hover:bg-slate-800 transition-colors ${open === s.id ? 'bg-slate-800/50' : ''}`}>
                      <td className="px-6 py-3 text-sm text-slate-300">{fmtDate(s.date, true)}</td>
                      <td className="px-6 py-3 text-sm text-slate-400 capitalize">
                        {pretty(s.exercise)}
                        <span className="block text-xs text-slate-500 normal-case">
                          {s.side ? `${s.side} · ` : ''}{s.measurement_source === 'research_pipeline' ? 'Research AI' : 'Legacy / unverified'}
                        </span>
                      </td>
                      <td className="px-6 py-3 text-sm text-slate-300">{s.total_reps}{s.target_reps ? ` / ${s.target_reps}` : ''}</td>
                      <td className="px-6 py-3 text-sm text-slate-300">{s.mean_rom != null ? `${s.mean_rom.toFixed(1)}°` : '—'}</td>
                      <td className="px-6 py-3 text-sm font-semibold" style={{ color: qualityColor(s.mean_quality) }}>
                        {s.mean_quality != null ? `${s.mean_quality.toFixed(0)}%` : '—'}
                      </td>
                      <td className="px-6 py-3 text-sm text-slate-400">{s.faulty_reps} / {s.reps.length}</td>
                      <td className="px-6 py-3 text-sm">
                        {s.target_reps == null ? <span className="text-slate-600">—</span>
                          : s.target_met ? <span className="text-emerald-400">Yes</span> : <span className="text-amber-400">No</span>}
                      </td>
                    </tr>
                    {open === s.id && (
                      <tr><td colSpan={7} className="p-0"><RepTable session={s} /></td></tr>
                    )}
                  </tbody>
                ))}
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  )
}
