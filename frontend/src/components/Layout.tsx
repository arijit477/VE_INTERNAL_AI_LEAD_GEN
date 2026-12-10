import { useState, type ReactNode } from 'react'
import { NavLink, useLocation } from 'react-router-dom'
import {
  Activity,
  BarChart3,
  Building2,
  Cpu,
  FileText,
  Inbox,
  KeyRound,
  Menu,
  Moon,
  Search,
  Settings,
  ShieldAlert,
  Sparkles,
  Sun,
  TrendingUp,
} from 'lucide-react'
import { getToken, setToken } from '../lib/api'

const NAV_ITEMS = [
  { to: '/', label: 'Overview', icon: BarChart3 },
  { to: '/leads', label: 'Lead Inbox', icon: Inbox },
  { to: '/research', label: 'Live Research', icon: Sparkles },
  { to: '/companies', label: 'Companies', icon: Building2 },
  { to: '/risk', label: 'Risk Review', icon: ShieldAlert },
  { to: '/opportunities', label: 'Opportunities', icon: TrendingUp },
  { to: '/reports', label: 'Report Centre', icon: FileText },
  { to: '/providers', label: 'Providers', icon: Cpu },
  { to: '/admin', label: 'Admin', icon: Settings },
  { to: '/health', label: 'System Health', icon: Activity },
]

export function Layout({
  searchQuery,
  onSearchChange,
  onTokenSaved,
  children,
}: {
  searchQuery: string
  onSearchChange: (q: string) => void
  onTokenSaved: () => void
  children: ReactNode
}) {
  const [dark, setDark] = useState(localStorage.getItem('theme') === 'dark')
  const [collapsed, setCollapsed] = useState(false)
  const [tokenInput, setTokenInput] = useState(getToken())
  const [showTokenBox, setShowTokenBox] = useState(!getToken())
  const location = useLocation()

  const activeNav = NAV_ITEMS.find(
    (item) =>
      item.to === '/'
        ? location.pathname === '/'
        : location.pathname.startsWith(item.to)
  )

  return (
    <div className={dark ? 'dark' : ''}>
      <div className="flex min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
        <aside
          className={`${
            collapsed ? 'w-16' : 'w-56'
          } flex shrink-0 flex-col border-r border-slate-800 bg-slate-900 text-slate-100 transition-all`}
        >
          <div className="flex items-center justify-between border-b border-slate-800 px-4 py-4">
            {!collapsed && (
              <span className="text-base font-semibold tracking-tight">
                <span className="mr-1.5 rounded bg-sky-100 px-1.5 py-0.5 text-xs font-bold text-slate-900">
                  VE
                </span>
                Intelligence
              </span>
            )}
            <button
              type="button"
              aria-label="Toggle sidebar"
              onClick={() => setCollapsed(!collapsed)}
              className="rounded p-1 text-slate-300 hover:bg-slate-800"
            >
              <Menu size={16} />
            </button>
          </div>
          <nav className="flex-1 space-y-1 p-2" aria-label="Primary navigation">
            {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
              <NavLink
                key={to}
                to={to}
                end={to === '/'}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-md px-3 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? 'bg-sky-900/70 text-white'
                      : 'text-slate-300 hover:bg-slate-800 hover:text-white'
                  }`
                }
              >
                <Icon size={16} className="shrink-0" />
                {!collapsed && <span>{label}</span>}
              </NavLink>
            ))}
          </nav>
          <div className="border-t border-slate-800 p-2">
            <button
              type="button"
              onClick={() => {
                const next = !dark
                setDark(next)
                localStorage.setItem('theme', next ? 'dark' : 'light')
              }}
              className="flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-sm text-slate-300 hover:bg-slate-800"
            >
              {dark ? <Sun size={16} /> : <Moon size={16} />}
              {!collapsed && <span>{dark ? 'Light theme' : 'Dark theme'}</span>}
            </button>
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex flex-wrap items-center justify-between gap-4 border-b border-slate-200 bg-white px-6 py-3 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center gap-3">
              <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
                VE Intelligence / {activeNav?.label ?? 'Workspace'}
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-3">
              <div className="relative">
                <Search
                  size={14}
                  className="pointer-events-none absolute left-2.5 top-2.5 text-slate-400"
                />
                <input
                  type="search"
                  value={searchQuery}
                  onChange={(e) => onSearchChange(e.target.value)}
                  placeholder="Filter leads or companies…"
                  aria-label="Global search"
                  className="w-56 rounded-md border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-sm focus:border-sky-600 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
                />
              </div>
              <button
                type="button"
                onClick={() => setShowTokenBox(!showTokenBox)}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
              >
                <KeyRound size={14} />
                {getToken() ? 'API Token Set' : 'Set API Token'}
              </button>
            </div>
          </header>

          {showTokenBox && (
            <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 bg-slate-100 px-6 py-2 text-xs dark:border-slate-800 dark:bg-slate-900/80">
              <label htmlFor="ve-api-token" className="font-medium">
                Bearer Token:
              </label>
              <input
                id="ve-api-token"
                type="password"
                value={tokenInput}
                onChange={(e) => setTokenInput(e.target.value)}
                placeholder="Paste personal access token from windows.py create-user"
                className="w-80 rounded border border-slate-300 bg-white px-2.5 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
              />
              <button
                type="button"
                onClick={() => {
                  setToken(tokenInput)
                  onTokenSaved()
                  setShowTokenBox(false)
                }}
                className="rounded bg-slate-900 px-3 py-1 font-medium text-white hover:bg-slate-800 dark:bg-sky-700"
              >
                Save Token
              </button>
            </div>
          )}

          <main className="mx-auto w-full max-w-7xl flex-1 p-6">{children}</main>
        </div>
      </div>
    </div>
  )
}
