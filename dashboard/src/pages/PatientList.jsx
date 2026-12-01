import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api'
import { matchesSearch } from '../utils/search'

export default function PatientList() {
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

  const shown = patients.filter(p => matchesSearch(p, query))

  return (
    <div className="p-8 max-w-4xl">
      <div className="flex items-center justify-between mb-6 gap-4 flex-wrap">
        <div>
          <h1 className="text-2xl font-semibold text-white">Patients</h1>
          <p className="text-sm text-slate-500">{patients.length} registered</p>
        </div>
        <input
          type="search"
          value={query}
          onChange={e => setQuery(e.target.value)}
          placeholder="Search by name or patient ID…"
          aria-label="Search patients"
          className="w-72 bg-slate-900 border border-slate-700 text-white rounded-lg px-4 py-2.5 text-sm placeholder-slate-600 focus:outline-none focus:border-blue-500"
        />
      </div>

      {loading && <p className="text-slate-500 text-sm">Loading…</p>}
      {!loading && shown.length === 0 && (
        <div className="bg-slate-900 border border-slate-800 rounded-xl p-10 text-center text-slate-500 text-sm">
          {query ? `No patients match “${query}”.` : 'No patients yet.'}
        </div>
      )}

      <div className="space-y-3">
        {shown.map(p => (
          <div key={p.id}
            onClick={() => navigate(`/patients/${p.id}`)}
            className="bg-slate-900 border border-slate-800 rounded-xl px-6 py-4 flex items-center justify-between hover:bg-slate-800 transition-colors cursor-pointer gap-4"
          >
            <div className="flex items-center gap-4 min-w-0">
              <div className="w-10 h-10 rounded-full bg-slate-700 flex items-center justify-center text-sm text-slate-300 font-medium flex-shrink-0">
                {p.name.split(' ').map(w => w[0]).join('').slice(0, 2)}
              </div>
              <div className="min-w-0">
                <p className="font-medium text-white truncate">{p.name}</p>
                <p className="text-xs text-slate-500 font-mono">{p.patient_id || `Record #${p.id}`}</p>
              </div>
            </div>
            <div className="flex items-center gap-6 text-sm flex-shrink-0">
              <div className="text-right hidden sm:block">
                <p className="text-slate-300">{p.total_sessions} sessions</p>
                <p className="text-xs text-slate-500">
                  {p.last_session ? `Last: ${new Date(p.last_session).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}` : 'No sessions yet'}
                </p>
              </div>
              <button
                onClick={e => { e.stopPropagation(); navigate('/live') }}
                className="text-xs bg-emerald-950 text-emerald-300 border border-emerald-800 px-3 py-1.5 rounded-lg hover:bg-emerald-900 transition-colors"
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
