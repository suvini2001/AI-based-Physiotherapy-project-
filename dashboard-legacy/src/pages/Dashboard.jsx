import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { useAuth } from '../context/AuthContext'
import { matchesSearch } from '../utils/search'

const DAY = 24 * 60 * 60 * 1000

function initials(name = '') {
  return name.split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase()
}

function patientStatus(p) {
  if (!p.last_session) return { label: 'No sessions yet', chip: 'bg-warm-100 text-warm-800' }
  const days = Math.floor((Date.now() - new Date(p.last_session).getTime()) / DAY)
  if (days > 7) return { label: `Inactive ${days} days`, chip: 'bg-alert-100 text-alert-800' }
  return { label: 'Active', chip: 'bg-brand-100 text-brand-700' }
}

function StatCard({ label, value, sub, tone = 'light' }) {
  const tones = {
    light: 'bg-white border border-line text-ink',
    dark: 'bg-ink text-white',
    alert: 'bg-alert-100 text-alert-800',
  }
  const subTone = tone === 'dark' ? 'text-ink-soft' : tone === 'alert' ? 'text-alert-800' : 'text-muted'
  return (
    <div className={`rounded-3xl p-6 ${tones[tone]}`}>
      <p className={`text-sm ${subTone}`}>{label}</p>
      <p className={`mt-2 font-display text-[44px] font-semibold leading-none ${tone === 'dark' ? 'text-brand-300' : ''}`}>{value}</p>
      {sub && <p className={`mt-3 text-[13px] ${subTone}`}>{sub}</p>}
    </div>
  )
}

export default function Dashboard() {
  const { physio } = useAuth()
  const [patients, setPatients] = useState([])
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState('')
  const navigate = useNavigate()

  useEffect(() => {
    api.getPatients()
      .then(r => setPatients(r.data))
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  const totalSessions = patients.reduce((s, p) => s + (p.total_sessions || 0), 0)
  const weekAgo = Date.now() - 7 * DAY
  const withRecent = patients.filter(p => p.last_session && new Date(p.last_session).getTime() >= weekAgo).length
  const needsAttention = patients.filter(p => !p.last_session || new Date(p.last_session).getTime() < weekAgo)
  const shown = patients.filter(p => matchesSearch(p, query))
  const romsWithData = patients.filter(p => p.last_rom)
  const avgRom = romsWithData.length
    ? (romsWithData.reduce((s, p) => s + p.last_rom, 0) / romsWithData.length).toFixed(0)
    : null

  const hour = new Date().getHours()
  const greeting = hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
  const today = new Date().toLocaleDateString('en-GB', { weekday: 'long', day: 'numeric', month: 'long' })

  return (
    <div className="mx-auto flex max-w-[1344px] flex-col gap-7 px-6 py-10 md:px-12">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="mb-1.5 text-sm text-muted">{today}</p>
          <h1 className="font-display text-4xl font-semibold tracking-tight">
            {greeting}, {physio?.name?.split(' ')[0]}
          </h1>
        </div>
        <div className="flex flex-wrap gap-3">
          <label htmlFor="dash-search" className="sr-only">Search patients</label>
          <input id="dash-search" type="search" value={query} onChange={e => setQuery(e.target.value)}
            placeholder="Search patients by name or ID"
            className="h-12 w-72 max-w-full rounded-xl border border-line-strong bg-white px-4 text-[15px] text-ink placeholder-[#8A93A0] focus:border-brand-600 focus:outline-none" />
          <button type="button" onClick={() => navigate('/patients')}
            className="h-12 rounded-xl bg-brand-600 px-6 text-[15px] font-semibold text-white transition-colors hover:bg-brand-700">
            All patients
          </button>
        </div>
      </header>

      <section aria-label="Key numbers" className="grid grid-cols-1 gap-5 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard label="Total patients" value={patients.length} sub={`${withRecent} active this week`} />
        <StatCard label="Total sessions" value={totalSessions} sub="prescribed and practice" />
        <StatCard label="Mean ROM, last session" value={avgRom ? `${avgRom}°` : '—'} sub="across patients with data" tone="dark" />
        <StatCard label="Need attention" value={needsAttention.length} sub="no session in the last 7 days" tone="alert" />
      </section>

      {needsAttention.length > 0 && (
        <section className="rounded-3xl border border-line bg-white p-6">
          <h2 className="mb-4 text-[17px] font-semibold">Needs attention</h2>
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            {needsAttention.slice(0, 4).map(p => {
              const st = patientStatus(p)
              return (
                <button key={p.id} type="button" onClick={() => navigate(`/patients/${p.id}`)}
                  className="flex items-center gap-4 rounded-2xl bg-[#FAFBF8] p-4 text-left transition-colors hover:bg-canvas">
                  <span className={`flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full font-bold ${st.chip}`}>{initials(p.name)}</span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold">{p.name}</span>
                    <span className="block truncate text-[13px] capitalize text-muted">
                      {p.prescription?.exercise?.replace('_', ' ') || 'No prescription yet'}
                    </span>
                  </span>
                  <span className={`whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-semibold ${st.chip}`}>{st.label}</span>
                </button>
              )
            })}
          </div>
        </section>
      )}

      <section className="overflow-hidden rounded-3xl border border-line bg-white">
        <div className="flex items-center justify-between border-b border-line px-6 py-5">
          <h2 className="text-[17px] font-semibold">Patient roster</h2>
          <button onClick={() => navigate('/patients')} className="text-sm font-semibold text-brand-600 hover:text-brand-700">
            View all →
          </button>
        </div>
        {loading ? (
          <div className="px-6 py-12 text-center text-sm text-muted">Loading…</div>
        ) : patients.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <p className="mb-4 text-sm text-muted">No patients yet.</p>
            <button onClick={() => navigate('/patient')}
              className="rounded-xl bg-ink px-5 py-3 text-sm font-semibold text-white">
              Register a fictional patient
            </button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[720px]">
              <thead>
                <tr className="text-left text-xs uppercase tracking-wider text-muted">
                  {['Patient', 'Exercise', 'Last session', 'ROM', 'Sessions', 'Status'].map(h => (
                    <th key={h} className="px-6 py-3.5 font-semibold">{h}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {shown.map(p => {
                  const st = patientStatus(p)
                  return (
                    <tr key={p.id} onClick={() => navigate(`/patients/${p.id}`)}
                      className="cursor-pointer border-t border-[#EEF0EB] transition-colors hover:bg-[#FAFBF8]">
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-3">
                          <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-full bg-brand-100 text-xs font-bold text-brand-700">
                            {initials(p.name)}
                          </div>
                          <div>
                            <p className="font-semibold">{p.name}</p>
                            <p className="text-xs text-muted">{p.patient_id || `Record #${p.id}`}</p>
                          </div>
                        </div>
                      </td>
                      <td className="px-6 py-4 text-sm capitalize">{p.prescription?.exercise?.replace('_', ' ') || '—'}</td>
                      <td className="px-6 py-4 text-sm">
                        {p.last_session ? new Date(p.last_session).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' }) : '—'}
                      </td>
                      <td className="px-6 py-4 text-sm font-semibold">{p.last_rom ? `${p.last_rom.toFixed(0)}°` : '—'}</td>
                      <td className="px-6 py-4 text-sm">{p.total_sessions}</td>
                      <td className="px-6 py-4"><span className={`whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-semibold ${st.chip}`}>{st.label}</span></td>
                    </tr>
                  )
                })}
                {shown.length === 0 && (
                  <tr><td colSpan={6} className="px-6 py-8 text-center text-sm text-muted">No patients match “{query}”.</td></tr>
                )}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
