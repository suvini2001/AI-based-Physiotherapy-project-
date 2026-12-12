import { badgeFor, TONE_CLASS } from '../live/quality'

/** Small pill: Live / Slow network / Weak network / Reconnecting… / Offline. */
export default function ConnectionBadge({ status, level = 0, publisherOnline, detail }) {
  const { text, tone } = badgeFor({ status, level, publisherOnline })
  return (
    <span role="status" aria-live="polite" title={detail || undefined}
      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-semibold ${TONE_CLASS[tone]}`}>
      <span className={`h-2 w-2 rounded-full ${tone === 'good' ? 'bg-emerald-500 animate-pulse' : tone === 'warn' ? 'bg-amber-500' : tone === 'bad' ? 'bg-red-500' : tone === 'wait' ? 'bg-sky-500 animate-pulse' : 'bg-slate-400'}`} />
      {text}
    </span>
  )
}
