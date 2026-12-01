import { useEffect, useMemo, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { matchesPatient } from '../utils/searchPatients'

export default function PatientList() {
  const [patients, setPatients] = useState([])
  const [loading, setLoading]   = useState(true)
  const [error, setError]       = useState('')
  const [query, setQuery]       = useState('')
  const navigate = useNavigate()

  useEffect(() => {
    api.getPatients()
      .then(r => setPatients(r.data))
      .catch(() => setError('Could not load patients.'))
      .finally(() => setLoading(false))
  }, [])

  const shown = useMemo(
    () => patients.filter(p => matchesPatient(p, query)).sort((a, b) => (a.name || '').localeCompare(b.name || '')),
    [patients, query],
  )

  return (
    <div className="max-w-3xl mx-auto p-8">
      <div className="flex items-center justify-between mb-6">
        <h1 className="text-2xl font-semibold text-white">Patients</h1>
        <span className="text-sm text-slate-500">
          {query.trim() ? `${shown.length} of ${patients.length}` : `${patients.length} registered`}
        </span>
      </div>

      <div className="relative mb-6">
        <svg className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" width="16" height="16" viewBox="0 0 24 24"
          fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
          <circle cx="11" cy="11" r="7" /><path d="M21 21l-4.3-4.3" />
        </svg>
        <input
          type="search" value={query} onChange={e => setQuery(e.target.value)}
          placeholder="Search patients by name or ID…" aria-label="Search patients"
          className="w-full bg-slate-900 border border-slate-800 text-white text-sm rounded-xl pl-10 pr-4 py-2.5 placeholder-slate-600 focus:outline-none focus:border-blue-500"
        />
      </div>

      {loading && <p className="text-slate-500 text-sm">Loading…</p>}
      {error && <p role="alert" className="text-red-400 text-sm">{error}</p>}
      {!loading && !error && shown.length === 0 && (
        <p className="text-slate-500 text-sm text-center py-10">
          {patients.length === 0 ? 'No patients yet.' : `No patient matches “${query.trim()}”.`}
        </p>
      )}

      <div className="space-y-3">
        {shown.map(p => (
          <div key={p.id}
            className="bg-slate-900 rounded-xl border border-slate-800 px-6 py-4 flex items-center justify-between hover:bg-slate-800 transition cursor-pointer"
            onClick={() => navigate(`/patients/${p.id}`)}
          >
            <div>
              <p className="font-medium text-white">{p.name}</p>
              <p className="text-sm text-slate-500">
                {p.patient_id || `Record #${p.id}`} · {p.total_sessions ?? 0} sessions
                {p.last_session ? ` · last ${new Date(p.last_session).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}` : ''}
                {p.notes ? ` · ${p.notes}` : ''}
              </p>
            </div>
            <div className="flex gap-3">
              <button
                onClick={e => { e.stopPropagation(); navigate('/live') }}
                className="text-sm bg-emerald-950 text-emerald-300 border border-emerald-900 px-3 py-1 rounded-lg hover:bg-emerald-900 transition"
              >
                Live
              </button>
              <button
                onClick={e => { e.stopPropagation(); navigate(`/patients/${p.id}`) }}
                className="text-sm bg-blue-950 text-blue-300 border border-blue-900 px-3 py-1 rounded-lg hover:bg-blue-900 transition"
              >
                History
              </button>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}
