
import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import axios from 'axios'

import { BASE } from '../api'

export default function PatientLogin() {
  const navigate = useNavigate()

  const [mode, setMode] = useState('login')
  const [name, setName] = useState('')
  const [patientId, setPatientId] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [newId, setNewId] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  function saveSession(data) {
    localStorage.removeItem('patient')

    sessionStorage.setItem(
      'patient_token',
      data.access_token
    )
  }

  async function handleLogin(e) {
    e.preventDefault()
    setError('')
    setLoading(true)

    try {
      const response = await axios.post(
        `${BASE}/patient/login-secure`,
        {
          patient_id: patientId.trim().toUpperCase(),
          password,
        }
      )

      saveSession(response.data)
      navigate('/patient/session')
    } catch (err) {
      setError(
        (typeof err.response?.data?.detail === 'string' ? err.response.data.detail : null) ||
        'Login failed. Please try again.'
      )
    } finally {
      setLoading(false)
    }
  }

  async function handleRegister(e) {
    e.preventDefault()
    setError('')

    if (!name.trim()) {
      setError('Please enter your full name.')
      return
    }

    if (password.length < 12) {
      setError('Password must contain at least 12 characters.')
      return
    }

    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }

    setLoading(true)

    try {
      const response = await axios.post(
        `${BASE}/patient/register-secure`,
        {
          name: name.trim(),
          password,
        }
      )

      saveSession(response.data)
      setNewId(response.data.patient.patient_id)
      setPassword('')
      setConfirmPassword('')
    } catch (err) {
      setError(
        (typeof err.response?.data?.detail === 'string' ? err.response.data.detail : null) ||
        'Registration failed.'
      )
    } finally {
      setLoading(false)
    }
  }

  function switchMode(nextMode) {
    setMode(nextMode)
    setError('')
    setPassword('')
    setConfirmPassword('')
  }

  // ==============================================
  // REGISTRATION SUCCESS
  // ==============================================

  if (newId) {
    return (
      <div className="min-h-screen bg-canvas flex items-center justify-center p-6 text-ink">
        <div className="w-full max-w-md rounded-2xl border border-line bg-white p-8 text-center">

          <div className="mb-5 text-5xl text-brand-600">
            ✓
          </div>

          <h1 className="text-2xl font-bold">
            Registration Successful!
          </h1>

          <p className="mt-3 text-sm text-[#46515F]">
            Your KinetiQ patient account is ready.
            Save your Patient ID securely.
          </p>

          <div className="mt-6 rounded-2xl bg-canvas p-5">
            <p className="text-xs text-[#46515F]">
              Your Patient ID
            </p>

            <p className="mt-2 break-all font-mono text-3xl font-bold text-brand-600">
              {newId}
            </p>
          </div>

          <button
            onClick={() => navigate('/patient/session')}
            className="mt-6 w-full rounded-2xl bg-brand-600 px-4 py-3 font-semibold hover:bg-brand-700"
          >
            Continue to Patient Dashboard
          </button>
        </div>
      </div>
    )
  }

  // ==============================================
  // LOGIN / REGISTRATION
  // ==============================================

  return (
    <div className="min-h-screen bg-canvas flex items-center justify-center p-6 text-ink">

      <div className="w-full max-w-md">

        <div className="mb-8 text-center">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-2xl bg-brand-600 text-2xl">
            +
          </div>

          <h1 className="text-3xl font-bold">
            KinetiQ
          </h1>

          <p className="mt-2 text-sm text-[#46515F]">
            Your physiotherapy exercise portal
          </p>
        </div>

        <div className="rounded-2xl border border-line bg-white p-7">

          <div className="mb-6 grid grid-cols-2 gap-2 rounded-2xl bg-canvas p-1">

            <button
              type="button"
              onClick={() => switchMode('login')}
              className={`rounded-lg py-3 text-sm font-medium ${
                mode === 'login'
                  ? 'bg-brand-600 text-white'
                  : 'text-[#46515F]'
              }`}
            >
              Login
            </button>

            <button
              type="button"
              onClick={() => switchMode('register')}
              className={`rounded-lg py-3 text-sm font-medium ${
                mode === 'register'
                  ? 'bg-brand-600 text-white'
                  : 'text-[#46515F]'
              }`}
            >
              Register
            </button>

          </div>

          <h2 className="mb-5 text-xl font-semibold">
            {mode === 'login'
              ? 'Patient Login'
              : 'Create Patient Account'}
          </h2>

          <form
            onSubmit={
              mode === 'login'
                ? handleLogin
                : handleRegister
            }
            className="space-y-5"
          >

            {mode === 'register' && (
              <div>
                <label className="mb-2 block text-sm text-[#2B3747]">
                  Full Name
                </label>

                <input
                  type="text"
                  value={name}
                  onChange={e => setName(e.target.value)}
                  required
                  maxLength={150}
                  autoComplete="name"
                  placeholder="Enter your full name"
                  className="w-full rounded-2xl border border-line-strong bg-canvas p-3 text-ink outline-none focus:border-brand-600"
                />
              </div>
            )}

            {mode === 'login' && (
              <div>
                <label className="mb-2 block text-sm text-[#2B3747]">
                  Patient ID
                </label>

                <input
                  type="text"
                  value={patientId}
                  onChange={e => setPatientId(e.target.value)}
                  required
                  autoComplete="username"
                  placeholder="Example: PT439699"
                  className="w-full rounded-2xl border border-line-strong bg-canvas p-3 text-ink outline-none focus:border-brand-600"
                />
              </div>
            )}

            <div>
              <label className="mb-2 block text-sm text-[#2B3747]">
                Password
              </label>

              <input
                type="password"
                value={password}
                onChange={e => setPassword(e.target.value)}
                required
                minLength={mode === 'register' ? 12 : undefined}
                maxLength={128}
                autoComplete={
                  mode === 'login'
                    ? 'current-password'
                    : 'new-password'
                }
                placeholder="Enter password"
                className="w-full rounded-2xl border border-line-strong bg-canvas p-3 text-ink outline-none focus:border-brand-600"
              />
            </div>

            {mode === 'register' && (
              <div>
                <label className="mb-2 block text-sm text-[#2B3747]">
                  Confirm Password
                </label>

                <input
                  type="password"
                  value={confirmPassword}
                  onChange={e => setConfirmPassword(e.target.value)}
                  required
                  minLength={12}
                  maxLength={128}
                  autoComplete="new-password"
                  placeholder="Confirm your password"
                  className="w-full rounded-2xl border border-line-strong bg-canvas p-3 text-ink outline-none focus:border-brand-600"
                />
              </div>
            )}

            {mode === 'register' && (
              <p className="text-xs text-[#46515F]">
                Use a unique password with at least
                12 characters.
              </p>
            )}

            {error && (
              <div
                role="alert"
                className="rounded-2xl border border-[#F3B8A5] bg-alert-100 p-3 text-sm text-[#B42318]"
              >
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-2xl bg-brand-600 py-3 font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
            >
              {loading
                ? 'Please wait...'
                : mode === 'login'
                  ? 'Login Securely'
                  : 'Create Account'}
            </button>

          </form>

        </div>

        <p className="mt-5 text-center text-xs text-muted">
          Development environment — fictional patient data only.
        </p>
      </div>
    </div>
  )
}
