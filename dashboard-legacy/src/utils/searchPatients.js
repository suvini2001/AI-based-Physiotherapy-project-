// Every word typed must appear in the patient's name or patient ID (any order, any case).
export function matchesPatient(patient, query) {
  const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
  if (words.length === 0) return true
  const haystack = `${patient.name || ''} ${patient.patient_id || ''}`.toLowerCase()
  return words.every(w => haystack.includes(w))
}
