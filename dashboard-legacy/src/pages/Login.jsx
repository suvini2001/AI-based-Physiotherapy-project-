import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { api } from '../api'

export default function Login() {
  const [id, setId] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const { login } = useAuth()
  const navigate = useNavigate()

  async function handleSubmit(e) {
    e.preventDefault()
    if (!id.trim() || !password) { setError('Enter your ID and password'); return }
    setError('')
    setLoading(true)
    try {
      const res = await api.login(id.trim(), password)
      login(res.data.access_token, res.data.physio)
      navigate('/', { replace: true })
    } catch (err) {
      setError(err.response?.data?.detail || 'Login failed — check your ID and password')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="min-h-screen bg-canvas flex">
      <div className="hidden lg:flex lg:w-1/2 flex-col justify-between p-14 bg-ink">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-brand-400 flex items-center justify-center">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#0E1B2C" strokeWidth="2" strokeLinecap="round">
              <path d="M22 12h-4l-3 9L9 3l-3 9H2"/>
            </svg>
          </div>
          <span className="text-white font-semibold text-lg tracking-tight">KinetiQ</span>
        </div>
        <div>
          <h1 className="text-5xl font-display font-semibold text-white leading-tight mb-6">
            Remote physiotherapy<br />
            <span className="text-brand-300">monitoring platform</span>
          </h1>
          <p className="text-ink-soft text-lg leading-relaxed max-w-md">
            Monitor patient exercise sessions in real time, track ROM progress over weeks,
            and review flagged movements — without the patient ever leaving home.
          </p>
          <div className="mt-12 grid grid-cols-3 gap-6">
            {[
              { value: 'Prototype', label: 'Not clinically validated' },
              { value: 'Simulated', label: 'Browser measurements' },
              { value: 'No video', label: 'Privacy preserved' },
            ].map(stat => (
              <div key={stat.label}>
                <div className="text-2xl font-bold text-white mb-1">{stat.value}</div>
                <div className="text-ink-soft text-sm">{stat.label}</div>
              </div>
            ))}
          </div>
        </div>
        <p className="text-ink-soft text-sm">University of Peradeniya · E/21/140 · 2026</p>
      </div>

      <div className="flex-1 flex items-center justify-center p-8 bg-canvas">
        <div className="w-full max-w-md">
          <div className="flex items-center gap-3 mb-10 lg:hidden">
            <div className="w-9 h-9 rounded-xl bg-brand-400 flex items-center justify-center">
              <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#0E1B2C" strokeWidth="2" strokeLinecap="round">
                <path d="M22 12h-4l-3 9L9 3l-3 9H2"/>
              </svg>
            </div>
            <span className="text-ink font-semibold text-lg">KinetiQ</span>
          </div>

          <h2 className="text-2xl font-semibold text-ink mb-1">Sign in</h2>
          <p className="text-[#46515F] text-sm mb-8">Use your physiotherapist ID and password</p>

          <form onSubmit={handleSubmit} className="space-y-5">
            <div>
              <label className="block text-sm text-[#46515F] mb-2">Physiotherapist ID</label>
              <input
                type="text"
                value={id}
                onChange={e => { setId(e.target.value.toUpperCase()); setError('') }}
                placeholder="DR001"
                className="w-full bg-white border border-line-strong text-ink rounded-lg px-4 py-3 text-sm placeholder-[#8A93A0] focus:outline-none focus:border-brand-600 focus:ring-1 focus:ring-brand-600 transition-colors font-mono tracking-wider"
                autoComplete="username"
                autoFocus
              />
            </div>
            <div>
              <label className="block text-sm text-[#46515F] mb-2">Password</label>
              <input
                type="password"
                value={password}
                onChange={e => { setPassword(e.target.value); setError('') }}
                placeholder="••••••••"
                className="w-full bg-white border border-line-strong text-ink rounded-lg px-4 py-3 text-sm placeholder-[#8A93A0] focus:outline-none focus:border-brand-600 focus:ring-1 focus:ring-brand-600 transition-colors"
                autoComplete="current-password"
              />
            </div>
            {error && (
              <div className="bg-alert-100 border border-[#F3B8A5] rounded-lg px-4 py-3 text-[#B42318] text-sm">
                {error}
              </div>
            )}
            <button
              type="submit"
              disabled={loading}
              className="w-full bg-brand-600 hover:bg-brand-700 disabled:opacity-50 text-white font-medium rounded-lg px-4 py-3 text-sm transition-colors mt-2"
            >
              {loading ? 'Signing in…' : 'Sign in'}
            </button>
          </form>

          <div className="mt-8 p-4 bg-white rounded-lg border border-line">
            <p className="text-[#46515F] text-xs">Use the local clinician account configured by the demo operator. Fictional data only.</p>
          </div>
        </div>
      </div>
    </div>
  )
}