/**
 * Adherence calendar: the last `weeks` weeks, one square per day.
 *   green  = at least one session that met the target reps
 *   amber  = exercised, but no session met the target
 *   grey   = no session that day
 */
export function dayKey(d) {
  const x = new Date(d)
  if (Number.isNaN(x.getTime())) return String(d).slice(0, 10)
  return `${x.getFullYear()}-${String(x.getMonth() + 1).padStart(2, '0')}-${String(x.getDate()).padStart(2, '0')}`
}

export function buildDays(sessions, targetReps, weeks = 5, today = new Date()) {
  const byDay = {}
  for (const s of sessions || []) {
    const k = dayKey(s.date)
    const met = targetReps ? (s.total_reps ?? 0) >= targetReps : true
    const cur = byDay[k] || { count: 0, met: false }
    byDay[k] = { count: cur.count + 1, met: cur.met || met }
  }
  const end = new Date(today.getFullYear(), today.getMonth(), today.getDate())
  // Start on a Monday so columns are weeks.
  const start = new Date(end)
  start.setDate(end.getDate() - (weeks * 7 - 1))
  start.setDate(start.getDate() - ((start.getDay() + 6) % 7))
  const days = []
  for (let d = new Date(start); d <= end; d.setDate(d.getDate() + 1)) {
    const k = dayKey(d)
    days.push({ key: k, date: new Date(d), ...(byDay[k] || { count: 0, met: false }) })
  }
  const active = days.filter(d => d.count > 0).length
  const metDays = days.filter(d => d.met && d.count > 0).length
  return { days, active, metDays }
}

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

export default function AdherenceCalendar({ sessions, targetReps, weeks = 5 }) {
  const { days, active, metDays } = buildDays(sessions, targetReps, weeks)
  const columns = []
  for (let i = 0; i < days.length; i += 7) columns.push(days.slice(i, i + 7))
  const color = d => d.count === 0 ? 'bg-[#E9ECE6]' : d.met ? 'bg-emerald-500' : 'bg-amber-400'
  return (
    <div>
      <div className="flex gap-3">
        <div className="grid grid-rows-7 gap-1.5 pt-0.5 text-[11px] text-muted">
          {WEEKDAYS.map(w => <span key={w} className="h-5 leading-5">{w}</span>)}
        </div>
        <div className="flex gap-1.5">
          {columns.map((col, c) => (
            <div key={c} className="grid grid-rows-7 gap-1.5">
              {col.map(d => (
                <div key={d.key} className={`h-5 w-5 rounded ${color(d)}`}
                  title={`${d.date.toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short' })}: ${d.count ? `${d.count} session${d.count > 1 ? 's' : ''}${d.met ? ', target met' : ', target not met'}` : 'no session'}`} />
              ))}
            </div>
          ))}
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-4 text-xs text-muted">
        <span><b className="text-ink">{active}</b> active days of {days.length}</span>
        <span><b className="text-ink">{metDays}</b> days met the target{targetReps ? ` (${targetReps} reps)` : ''}</span>
        <span className="flex items-center gap-1"><span className="h-3 w-3 rounded bg-emerald-500" />target met</span>
        <span className="flex items-center gap-1"><span className="h-3 w-3 rounded bg-amber-400" />below target</span>
        <span className="flex items-center gap-1"><span className="h-3 w-3 rounded bg-[#E9ECE6]" />no session</span>
      </div>
    </div>
  )
}
