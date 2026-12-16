/** Labels and time text for the patient list's attention flags (rules: backend/attention.py). */
export const REASON_LABEL = {
  flagged_by_review: 'Flagged by review',
  rom_declining: 'ROM dropping',
  no_session_in_7_days: 'No session in 7 days',
  low_adherence: 'Below target',
  no_sessions_in_30_days: 'No sessions in 30 days',
}

/** "3 h ago", "2 days ago" — how long since the patient's device was last in touch. */
export function sinceText(iso, now = Date.now()) {
  if (!iso) return 'never'
  const t = new Date(iso).getTime()
  if (Number.isNaN(t)) return iso
  const mins = Math.max(0, Math.round((now - t) / 60000))
  if (mins < 60) return `${mins} min ago`
  const hours = Math.round(mins / 60)
  if (hours < 36) return `${hours} h ago`
  return `${Math.round(hours / 24)} days ago`
}
