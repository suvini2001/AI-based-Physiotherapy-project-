import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { matchesSearch } from '../utils/search'
import { REASON_LABEL, sinceText } from '../utils/attention'

export default function PatientList() {
  const [patients, setPatients] = useState([])
  const [loading, setLoading] = useState(true)
  const [query, setQuery] = useState('')
  const [onlyAttention, setOnlyAttention] = useState(false)
  const navigate = useNavigate()

  useEffect(() => {
    api.getPatients()
      .then(r => setPatients(r.data))
      .catch(() => {})
      .finally(() => setLoading(false))
  }, [])

  // The server already sorts: needs attention first, most serious reason first.
  const shown = patients.filter(p => matchesSearch(p, query) && (!onlyAttention || p.needs_attention))
  const attentionCount = patients.filter(p => p.needs_attention).length

  return (
    <div className="mx-auto max-w-5xl px-6 py-10 md:px-12">
      <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="font-display text-4xl font-semibold tracking-tight">Patients</h1>
          <p className="mt-1 text-sm text-muted">{patients.length} registered · {attentionCount} need attention</p>
        </div>
        <label className="flex items-center gap-2 text-sm text-[#3D4855]">
          <input type="checkbox" checked={onlyAttention} onChange={e => setOnlyAttention(e.target.checked)} className="h-4 w-4 accent-brand-600" />
          Needs attention only
        </label>
        <label htmlFor="patient-search" className="sr-only">Search patients</label>
        <input
          id="patient-search"
          type="search"
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="Search by name or patient ID…"
          className="h-12 w-80 max-w-full rounded-xl border border-line-strong bg-white px-4 text-[15px] text-ink placeholder-[#8A93A0] focus:border-brand-600 focus:outline-none"
        />
      </div>

      {loading && <p className="text-sm text-muted">Loading…</p>}
      {!loading && shown.length === 0 && (
        <div className="rounded-3xl border border-line bg-white p-10 text-center text-sm text-muted">
          {query ? `No patients match “${query}”.` : 'No patients yet.'}
        </div>
      )}

      <div className="space-y-3">
        {shown.map(p => (
          <div key={p.id}
            onClick={() => navigate(`/patients/${p.id}`)}
            className="flex cursor-pointer items-center justify-between gap-4 rounded-2xl border border-line bg-white px-6 py-4 transition-colors hover:border-brand-400"
          >
            <div className="flex min-w-0 items-center gap-4">
              <div className="flex h-11 w-11 flex-shrink-0 items-center justify-center rounded-full bg-brand-100 text-sm font-bold text-brand-700">
                {p.name.split(' ').map(w => w[0]).join('').slice(0, 2).toUpperCase()}
              </div>
              <div className="min-w-0">
                <p className="truncate font-semibold">{p.name}</p>
                <p className="text-xs text-muted">{p.patient_id || `Record #${p.id}`}</p>
                {p.needs_attention && (
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {(p.attention_reasons || []).map(r => (
                      <span key={r} className="rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 text-[11px] font-semibold text-amber-900">{REASON_LABEL[r] || r}</span>
                    ))}
                  </div>
                )}
              </div>
            </div>
            <div className="flex flex-shrink-0 items-center gap-6 text-sm">
              <div className="hidden text-right sm:block">
                <p className="font-semibold">{p.total_sessions} sessions</p>
                <p className="text-xs text-muted">
                  {p.last_session ? `Last: ${new Date(p.last_session).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}` : 'No sessions yet'}
                </p>
                <p className="text-xs text-muted" title={p.last_synced || ''}>Last synced: {sinceText(p.last_synced)}</p>
              </div>
              <button
                onClick={e => { e.stopPropagation(); navigate(`/live?patient=${p.id}`) }}
                disabled={!p.assigned_to_me}
                title={p.assigned_to_me ? 'Watch live' : 'Only the assigned clinician can watch live'}
                className="h-10 rounded-xl bg-ink px-4 text-xs font-semibold text-white transition-colors hover:bg-ink-2 disabled:opacity-40"
              >
                Live
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
