import { useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, ReferenceArea } from 'recharts'
import { api } from '../api'
import { LiveClient } from '../live/liveClient'
import { LEVEL_LABEL } from '../live/quality'
import ConnectionBadge from '../components/ConnectionBadge'
import SkeletonCanvas from '../components/SkeletonCanvas'
import { targetBand } from '../live/targetBand'

const MAX_POINTS = 150          // 15 s at 10 frames a second
const STATE_LABEL = {
  READY: 'Ready', CALIB: 'Calibrating', COUNT: 'Counting', COMPLETE: 'Complete',
  TRACKING_LOST: 'Tracking lost', CALIBRATION_FAILED: 'Calibration failed',
}

function StatPill({ label, value, color = 'text-ink' }) {
  return (
    <div className="bg-canvas border border-line-strong rounded-2xl px-5 py-4 text-center min-w-28">
      <p className={`text-2xl font-bold ${color} mb-0.5`}>{value}</p>
      <p className="text-muted text-xs">{label}</p>
    </div>
  )
}

export default function LiveView() {
  const [params] = useSearchParams()
  const [patients, setPatients] = useState([])
  const [patientId, setPatientId] = useState(params.get('patient') || '')
  const [status, setStatus] = useState('offline')
  const [detail, setDetail] = useState('')
  const [level, setLevel] = useState(0)
  const [publisherOnline, setPublisherOnline] = useState(null)
  const [stats, setStats] = useState(null)
  const [data, setData] = useState([])
  const [latest, setLatest] = useState(null)
  const [pose, setPose] = useState([])
  const [jointIds, setJointIds] = useState(null)
  const [events, setEvents] = useState([])
  const [lastFault, setLastFault] = useState(null)
  const client = useRef(null)

  useEffect(() => {
    api.getPatients().then(r => {
      setPatients(r.data)
      if (!patientId) {
        const first = r.data.find(p => p.assigned_to_me) || r.data[0]
        if (first) setPatientId(String(first.id))
      }
    }).catch(() => {})
    return () => client.current?.stop()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const patient = patients.find(p => String(p.id) === String(patientId))
  const connected = status !== 'offline' && status !== 'refused'

  function connect() {
    client.current?.stop()
    setData([]); setLatest(null); setPose([]); setEvents([]); setStats(null); setDetail(''); setLastFault(null)
    const c = new LiveClient({
      role: 'subscriber',
      client: 'dashboard',
      getTicket: async () => (await api.liveTicket(patientId)).data,
      on: {
        status: (s, why) => { setStatus(s); if (why) setDetail(why) },
        level: (l) => setLevel(l),
        presence: (online) => setPublisherOnline(online),
        stats: (s) => { setStats(s); setLevel(s.level); setPublisherOnline(s.publisher_online) },
        frame: (f) => {
          setLatest(f)
          setData(prev => {
            const point = { t: f.timestamp.toFixed(1), angle: f.joint_angle }
            if (prev.length && prev.at(-1).t === point.t) return prev
            return [...prev, point].slice(-MAX_POINTS)
          })
        },
        pose: (landmarks) => setPose(landmarks),
        event: (e) => {
          if (e.name === 'session_start') {
            setData([]); setEvents([])
            if (e.data?.joint_ids) setJointIds(e.data.joint_ids)
          }
          if (e.data?.faults?.length) setLastFault(e.data.faults[0])
          setEvents(prev => [e, ...prev].slice(0, 30))
        },
      },
    })
    client.current = c
    c.start()
  }

  function disconnect() {
    client.current?.stop()
    client.current = null
    setStatus('offline'); setPublisherOnline(null)
  }

  const angles = data.map(d => d.angle).filter(a => a != null)
  const band = useMemo(() => targetBand(patient?.prescription?.exercise, patient?.prescription?.target_rom, angles),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [patient?.prescription?.exercise, patient?.prescription?.target_rom, data])
  const frameAge = stats?.frame_age_p50_ms != null
    ? Math.round(stats.frame_age_p50_ms + (stats.rtt_ms ?? 0) / 2) : null

  return (
    <div className="p-8">
      <div className="mb-8">
        <h1 className="text-2xl font-semibold text-ink mb-1">Live session</h1>
        <p className="text-[#46515F] text-sm">Measurements and a stick-figure skeleton, sent live. No video is streamed. Only patients assigned to you can be watched.</p>
      </div>

      <div className="bg-white border border-line rounded-2xl p-5 mb-6 flex items-end gap-4 flex-wrap">
        <div>
          <label htmlFor="live-patient" className="text-[#46515F] text-xs mb-1 block">Patient</label>
          <select id="live-patient" value={patientId} onChange={e => setPatientId(e.target.value)} disabled={connected}
            className="bg-canvas border border-line-strong text-ink text-sm rounded-lg px-3 py-2 focus:outline-none focus:border-brand-600 disabled:opacity-50 min-w-44">
            {patients.map(p => (
              <option key={p.id} value={p.id} disabled={!p.assigned_to_me}>
                {p.name}{p.assigned_to_me ? '' : ' (not assigned to you)'}
              </option>
            ))}
            {patients.length === 0 && <option value="">No patients</option>}
          </select>
        </div>
        {!connected ? (
          <button disabled={!patient?.assigned_to_me} onClick={connect}
            className="bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white text-sm font-medium px-5 py-2 rounded-lg transition-colors">
            Connect
          </button>
        ) : (
          <button onClick={disconnect}
            className="bg-ink hover:bg-ink-2 text-white text-sm font-medium px-5 py-2 rounded-lg transition-colors">
            Disconnect
          </button>
        )}
        <div className="ml-auto flex flex-col items-end gap-1">
          <ConnectionBadge status={status} level={level} publisherOnline={publisherOnline} detail={detail} />
          {connected && (
            <span className="text-[11px] text-muted">
              {LEVEL_LABEL[level]}
              {frameAge != null && <> · about {frameAge} ms behind</>}
              {stats?.rtt_ms != null && <> · round trip {Math.round(stats.rtt_ms)} ms</>}
              {stats?.dropped ? <> · {stats.dropped} old frames skipped</> : null}
            </span>
          )}
        </div>
      </div>

      {status === 'refused' && <p role="alert" className="mb-4 text-[#B42318]">Could not open the live view: {detail || 'not allowed'}.</p>}
      {connected && publisherOnline === false && (
        <p role="status" className="mb-4 text-sm text-[#46515F]">Connected. Waiting for the patient to start a prescribed exercise session…</p>
      )}

      <div className="flex gap-4 mb-6 flex-wrap">
        <StatPill label="Joint angle" value={latest?.joint_angle != null ? `${latest.joint_angle.toFixed(0)}°` : '—'} color="text-[#1D3F7A]" />
        <StatPill label="State" value={latest ? STATE_LABEL[latest.state] || latest.state : '—'} />
        <StatPill label={`Reps${patient?.prescription?.target_reps ? ` of ${patient.prescription.target_reps}` : ''}`} value={latest?.rep_count ?? '—'} color="text-brand-600" />
        <div className="bg-canvas border border-line-strong rounded-2xl px-5 py-4 text-center min-w-28">
          <p className="text-sm font-semibold mb-1 mt-1 text-ink">{lastFault || latest?.fault || 'None'}</p>
          <p className="text-muted text-xs">Last fault</p>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_380px]">
        <div className="bg-white border border-line rounded-2xl p-6">
          <div className="flex items-center justify-between mb-5">
            <h2 className="text-sm font-medium text-ink">Joint angle, last 15 seconds</h2>
            {band && <span className="text-xs text-muted">Shaded: prescribed range of motion ({patient.prescription.target_rom}°)</span>}
          </div>
          {data.length === 0 ? (
            <div className="flex items-center justify-center h-56 text-muted text-sm flex-col gap-2">
              {connected ? <span>Waiting for frames…</span>
                : <><p>Connect to a live session to see the angle chart.</p>
                    <p className="text-xs">The patient must start a prescribed camera session.</p></>}
            </div>
          ) : (
            <div style={{ height: 300 }}>
              <ResponsiveContainer width="100%" height="100%">
                <LineChart data={data} margin={{ top: 5, right: 10, bottom: 5, left: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#E3E6DF" />
                  {band && <ReferenceArea y1={band.y1} y2={band.y2} fill="#10b981" fillOpacity={0.12} stroke="#10b981" strokeOpacity={0.4} ifOverflow="extendDomain" />}
                  <XAxis dataKey="t" tick={{ fontSize: 10, fill: '#64748b' }} axisLine={false} tickLine={false} />
                  <YAxis tick={{ fontSize: 11, fill: '#64748b' }} axisLine={false} tickLine={false}
                    tickFormatter={v => `${v}°`} domain={[0, 180]} />
                  <Tooltip formatter={(v) => [v != null ? `${v.toFixed(1)}°` : '—', 'Angle']}
                    contentStyle={{ background: '#FFFFFF', border: '1px solid #334155', borderRadius: 8, fontSize: 12 }} />
                  <Line type="monotone" dataKey="angle" stroke="#38bdf8" strokeWidth={2} dot={false} isAnimationActive={false} connectNulls={false} />
                </LineChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>

        <div className="space-y-6">
          <div className="bg-white border border-line rounded-2xl p-6">
            <h2 className="text-sm font-medium text-ink mb-4">Skeleton</h2>
            <SkeletonCanvas landmarks={pose} jointIds={jointIds} width={330} height={250}
              label={level >= 2 ? 'Skeleton paused: slow network' : 'No skeleton yet'} />
          </div>
          <div className="bg-white border border-line rounded-2xl p-6">
            <h2 className="text-sm font-medium text-ink mb-3">Events</h2>
            {events.length === 0 ? <p className="text-xs text-muted">Reps and phase changes appear here.</p> : (
              <ul className="space-y-1.5 text-xs">
                {events.map(e => (
                  <li key={e.seq ?? e.id} className="flex justify-between gap-3">
                    <span className="font-semibold">{e.name === 'rep_done' ? `Rep ${e.data?.rep_count}` : e.name === 'phase' ? STATE_LABEL[e.data?.phase] || e.data?.phase : e.name.replaceAll('_', ' ')}</span>
                    <span className="text-muted">
                      {e.data?.rom != null && `ROM ${Math.round(e.data.rom)}°`}
                      {e.data?.quality_score != null && ` · ${Math.round(e.data.quality_score)}%`}
                      {e.data?.faults?.length ? ` · ${e.data.faults.join(', ')}` : ''}
                    </span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
