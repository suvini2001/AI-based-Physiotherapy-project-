import axios from 'axios'
import { cached, clearOwner } from './offline/readCache'

export const BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'

// ---- Doctor read cache (Week 6): every doctor read below is also saved on
// this device, so the last viewed data can be reviewed with the internet off.
export function doctorOwner() {
  try { return `clinician:${JSON.parse(localStorage.getItem('physio_user'))?.id ?? 'unknown'}` } catch { return 'clinician:unknown' }
}
export const CACHE_EVENT = 'physiotrack:read-cache'
function cachedGet(key, fetcher) {
  return cached(doctorOwner(), key, fetcher).then(result => {
    globalThis.dispatchEvent?.(new CustomEvent(CACHE_EVENT, { detail: result }))
    return result
  })
}
export function clearDoctorCache() {
  return clearOwner(doctorOwner())
}

function authHeaders() {
  const token = localStorage.getItem('physio_token')
  return token ? { Authorization: `Bearer ${token}` } : {}
}

export const api = {
  login: (id, password) => {
    const form = new URLSearchParams()
    form.append('username', id)
    form.append('password', password)
    return axios.post(`${BASE}/auth/login`, form, {
      headers: { 'Content-Type': 'application/x-www-form-urlencoded' }
    })
  },

  getLive: (patientId) => axios.get(`${BASE}/api/patients/${patientId}/ai-live`, { headers: authHeaders() }),

  getPatients: () =>
    cachedGet('patients', () => axios.get(`${BASE}/api/patients`, { headers: authHeaders() })),

  createPatient: (data) =>
    axios.post(`${BASE}/api/patients`, data, { headers: authHeaders() }),

  getSessions: (patientId) =>
    cachedGet(`sessions/${patientId}`, () => axios.get(`${BASE}/api/patients/${patientId}/sessions`, { headers: authHeaders() })),

  getReps: (sessionId) =>
    cachedGet(`reps/${sessionId}`, () => axios.get(`${BASE}/api/sessions/${sessionId}/reps`, { headers: authHeaders() })),

  getExerciseHistory: (patientId, { exercise, days } = {}) =>
    cachedGet(`history/${patientId}/${exercise || 'all'}/${days || 'all'}`, () => axios.get(`${BASE}/api/patients/${patientId}/exercise-history`, {
      headers: authHeaders(),
      params: { ...(exercise ? { exercise } : {}), ...(days ? { days } : {}) },
    })),

  setPrescription: (data) =>
    axios.post(`${BASE}/api/prescriptions`, data, { headers: authHeaders() }),


  getFeedback: (sessionId) =>
    axios.get(`${BASE}/api/sessions/${sessionId}/feedback`, { headers: authHeaders() }),
  addFeedback: (sessionId, data) =>
    axios.post(`${BASE}/api/sessions/${sessionId}/feedback`, data, { headers: authHeaders() }),
  getFaultCounts: (patientId) =>
    cachedGet(`faults/${patientId}`, () => axios.get(`${BASE}/api/patients/${patientId}/fault-counts`, { headers: authHeaders() })),

  // Live channel and Week 6 doctor tools
  liveTicket: (patientId) =>
    axios.post(`${BASE}/api/ws-ticket`, { patient_id: Number(patientId) }, { headers: authHeaders() }),
  getSummary: (patientId) =>
    cachedGet(`summary/${patientId}`, () => axios.get(`${BASE}/api/patients/${patientId}/summary`, { headers: authHeaders() })),
  getReplay: (sessionId) =>
    cachedGet(`replay/${sessionId}`, () => axios.get(`${BASE}/api/sessions/${sessionId}/replay`, { headers: authHeaders() })),

  // Agent reporting layer: the physiotherapist reads the agents' insights for a
  // session and approves, edits or rejects the coaching draft.
  getInsights: (sessionId) =>
    axios.get(`${BASE}/api/sessions/${sessionId}/insights`, { headers: authHeaders() }),
  reviewCoaching: (insightId, data) =>
    axios.post(`${BASE}/api/insights/${insightId}/review`, data, { headers: authHeaders() }),
}
/** 'patient:<id>' from the signed-in patient's token (the id the server put in it). */
export function patientOwner() {
  try {
    const token = sessionStorage.getItem('patient_token')
    const payload = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')))
    return `patient:${payload.sub}`
  } catch { return 'patient:unknown' }
}
function patientCached(key, fetcher) {
  return cached(patientOwner(), key, fetcher).then(result => {
    globalThis.dispatchEvent?.(new CustomEvent(CACHE_EVENT, { detail: result }))
    return result
  })
}
export function clearPatientSession() {
  // The read cache goes; the OUTBOX stays: it holds results not yet uploaded.
  clearOwner(patientOwner())
  sessionStorage.removeItem('patient_token')
  localStorage.removeItem('patient')
}

export const patientClient = axios.create({ baseURL: BASE, timeout: 10000 })
patientClient.interceptors.request.use(config => {
  const token = sessionStorage.getItem('patient_token')
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})
patientClient.interceptors.response.use(response => response, error => {
  if (error.response?.status === 401 && sessionStorage.getItem('patient_token')) {
    clearPatientSession()
    window.location.replace('/patient')
  }
  return Promise.reject(error)
})
export const patientApi = {
  aiStatus: () => patientClient.get('/patient/me/ai-status', { timeout: 120000 }),
  // Offline: these return the last saved copy (fromCache: true) so the app still opens.
  me: () => patientCached('me', () => patientClient.get('/patient/me')),
  lastSession: () => patientCached('last-session', () => patientClient.get('/patient/me/last-session')),
  feedback: () => patientCached('feedback', () => patientClient.get('/patient/me/feedback')),
  prescription: (haveVersion) => patientCached('prescription', () => patientClient.get('/patient/me/prescription', { params: haveVersion != null ? { have_version: haveVersion } : {} })),
  finishSession: (aiSessionId) => patientClient.post(`/patient/me/ai-sessions/${aiSessionId}/finish`, null, { timeout: 30000 }),
  liveTicket: () => patientClient.post('/patient/me/ws-ticket'),
  // Only coaching the physiotherapist approved; { message: null } until then.
  getCoaching: () => patientCached('coaching', () => patientClient.get('/patient/me/coaching')),
}
