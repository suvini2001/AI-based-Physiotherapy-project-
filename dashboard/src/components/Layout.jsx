import { Outlet, NavLink, useNavigate } from 'react-router-dom'
import OfflineBanner from './OfflineBanner'
import { useAuth } from '../context/AuthContext'

const NAV = [
  { to: '/', label: 'Overview', exact: true, icon: (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <rect x="3" y="3" width="7" height="7"/><rect x="14" y="3" width="7" height="7"/>
      <rect x="3" y="14" width="7" height="7"/><rect x="14" y="14" width="7" height="7"/>
    </svg>
  )},
  { to: '/patients', label: 'Patients', icon: (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/>
      <circle cx="9" cy="7" r="4"/>
      <path d="M23 21v-2a4 4 0 0 0-3-3.87M16 3.13a4 4 0 0 1 0 7.75"/>
    </svg>
  )},
  { to: '/live', label: 'Live session', icon: (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round">
      <path d="M22 12h-4l-3 9L9 3l-3 9H2"/>
    </svg>
  )},
]

export default function Layout() {
  const { physio, logout } = useAuth()
  const navigate = useNavigate()

  function handleLogout() {
    logout()
    navigate('/login', { replace: true })
  }

  return (
    <div className="flex h-screen flex-col bg-canvas font-sans text-ink md:flex-row">
      <aside className="flex flex-shrink-0 flex-col bg-ink text-white md:w-64">
        <div className="flex items-center gap-3 px-6 py-6">
          <div className="flex h-9 w-9 flex-shrink-0 items-center justify-center rounded-xl bg-brand-400">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="#0E1B2C" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M4 17 L10 8 L14 14 L20 5"/>
            </svg>
          </div>
          <span className="font-display text-xl font-bold tracking-tight">KinetiQ</span>
        </div>

        <nav aria-label="Main" className="flex flex-1 gap-1 overflow-x-auto px-4 pb-4 md:flex-col md:overflow-visible">
          {NAV.map(({ to, label, icon, exact }) => (
            <NavLink
              key={to}
              to={to}
              end={exact}
              className={({ isActive }) =>
                `flex items-center gap-3 whitespace-nowrap rounded-xl px-4 py-3 text-[15px] transition-colors ${
                  isActive
                    ? 'bg-ink-2 font-semibold text-white'
                    : 'text-[#C9D2DE] hover:bg-ink-2 hover:text-white'
                }`
              }
            >
              {icon}
              {label}
            </NavLink>
          ))}
        </nav>

        <div className="hidden p-4 md:block">
          <div className="flex items-center gap-3 rounded-2xl bg-ink-3 p-3">
            <div className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-full bg-brand-400 text-sm font-bold text-ink">
              {physio?.name?.split(' ').map(w => w[0]).join('').slice(0, 2)}
            </div>
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-semibold text-white">{physio?.name}</p>
              <p className="truncate text-xs text-ink-soft">{physio?.id}</p>
            </div>
            <button onClick={handleLogout} title="Sign out" aria-label="Sign out"
              className="flex h-10 w-10 flex-shrink-0 items-center justify-center rounded-lg text-ink-soft transition-colors hover:bg-ink-2 hover:text-white">
              <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true">
                <path d="M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4"/>
                <polyline points="16,17 21,12 16,7"/>
                <line x1="21" y1="12" x2="9" y2="12"/>
              </svg>
            </button>
          </div>
        </div>
      </aside>

      <main className="min-w-0 flex-1 overflow-auto bg-canvas">
        <OfflineBanner />
        <Outlet />
      </main>
    </div>
  )
}
