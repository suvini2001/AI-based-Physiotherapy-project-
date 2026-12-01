// Case-insensitive match on patient name or patient ID (e.g. "PT123456").
export function matchesSearch(patient, query) {
  const q = query.trim().toLowerCase()
  if (!q) return true
  return Boolean(patient.name?.toLowerCase().includes(q) || patient.patient_id?.toLowerCase().includes(q))
}
