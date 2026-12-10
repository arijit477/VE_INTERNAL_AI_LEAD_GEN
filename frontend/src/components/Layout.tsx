import { useEffect, useRef, useState, type ReactNode } from 'react'
import { useQuery } from '@tanstack/react-query'
import { NavLink, useLocation, useNavigate } from 'react-router-dom'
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
  X,
} from 'lucide-react'
import { api, getToken, setToken } from '../lib/api'
import { StatusBadge } from './Ui'
import { useToast } from './Toast'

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
  const [mobileOpen, setMobileOpen] = useState(false)
  const [tokenInput, setTokenInput] = useState(getToken())
  const [showTokenBox, setShowTokenBox] = useState(!getToken())
  const searchRef = useRef<HTMLInputElement>(null)
  const location = useLocation()
  const navigate = useNavigate()
  const { notify } = useToast()

  const meQuery = useQuery({
    queryKey: ['auth-me'],
    queryFn: api.me,
    enabled: Boolean(getToken()),
    retry: false,
  })

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        searchRef.current?.focus()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const activeNav = NAV_ITEMS.find((item) =>
    item.to === '/'
      ? location.pathname === '/'
      : location.pathname.startsWith(item.to)
  )

  const sidebarContent = (isMobile: boolean) => (
    <>
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3.5">
        {(!collapsed || isMobile) && (
          <span className="text-sm font-semibold tracking-tight text-white">
            <span className="mr-1.5 rounded bg-sky-100 px-1.5 py-0.5 text-xs font-bold text-slate-900">
              VE
            </span>
            Intelligence
          </span>
        )}
        <button
          type="button"
          aria-label={isMobile ? 'Close navigation' : 'Toggle sidebar'}
          onClick={() => (isMobile ? setMobileOpen(false) : setCollapsed(!collapsed))}
          className="rounded p-1 text-slate-300 hover:bg-slate-800"
        >
          {isMobile ? <X size={16} /> : <Menu size={16} />}
        </button>
      </div>
      <nav className="flex-1 space-y-1 p-2" aria-label="Primary navigation">
        {NAV_ITEMS.map(({ to, label, icon: Icon }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            onClick={() => isMobile && setMobileOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-2.5 rounded-md px-3 py-2 text-[13px] font-medium transition-colors ${
                isActive
                  ? 'bg-sky-900/70 text-white'
                  : 'text-slate-300 hover:bg-slate-800 hover:text-white'
              }`
            }
          >
            <Icon size={16} className="shrink-0" />
            {(!collapsed || isMobile) && <span>{label}</span>}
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
          className="flex w-full items-center gap-2.5 rounded-md px-3 py-2 text-[13px] text-slate-300 hover:bg-slate-800"
        >
          {dark ? <Sun size={16} /> : <Moon size={16} />}
          {(!collapsed || isMobile) && (
            <span>{dark ? 'Light theme' : 'Dark theme'}</span>
          )}
        </button>
      </div>
    </>
  )

  return (
    <div className={dark ? 'dark' : ''}>
      <div className="flex min-h-screen bg-slate-50 text-slate-900 dark:bg-slate-950 dark:text-slate-100">
        {/* Desktop Sidebar */}
        <aside
          className={`${
            collapsed ? 'w-16' : 'w-56'
          } hidden shrink-0 flex-col border-r border-slate-800 bg-slate-900 text-slate-100 transition-all md:flex`}
        >
          {sidebarContent(false)}
        </aside>

        {/* Mobile Drawer */}
        {mobileOpen && (
          <div className="fixed inset-0 z-40 flex md:hidden">
            <div
              className="fixed inset-0 bg-slate-950/60"
              onClick={() => setMobileOpen(false)}
            />
            <aside className="relative z-50 flex w-64 flex-col bg-slate-900 text-slate-100">
              {sidebarContent(true)}
            </aside>
          </div>
        )}

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-2.5 sm:px-6 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center gap-2.5">
              <button
                type="button"
                aria-label="Open menu"
                onClick={() => setMobileOpen(true)}
                className="rounded p-1.5 text-slate-600 hover:bg-slate-100 md:hidden dark:text-slate-300 dark:hover:bg-slate-800"
              >
                <Menu size={18} />
              </button>
              <span className="text-xs font-medium text-slate-500 dark:text-slate-400">
                VE Intelligence /{' '}
                <span className="text-slate-800 dark:text-slate-200">
                  {activeNav?.label ?? 'Workspace'}
                </span>
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <form
                onSubmit={(e) => {
                  e.preventDefault()
                  if (
                    !location.pathname.startsWith('/leads') &&
                    !location.pathname.startsWith('/companies')
                  ) {
                    navigate('/leads')
                  }
                }}
                className="relative"
              >
                <Search
                  size={14}
                  className="pointer-events-none absolute left-2.5 top-2.5 text-slate-400"
                />
                <input
                  ref={searchRef}
                  type="search"
                  value={searchQuery}
                  onChange={(e) => onSearchChange(e.target.value)}
                  placeholder="Search leads/companies (Ctrl+K)"
                  aria-label="Global search"
                  className="w-56 rounded-md border border-slate-200 bg-slate-50 py-1.5 pl-8 pr-3 text-xs focus:border-sky-600 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
                />
              </form>

              {meQuery.data && <StatusBadge status={meQuery.data.role} />}

              <button
                type="button"
                onClick={() => setShowTokenBox(!showTokenBox)}
                className="inline-flex items-center gap-1.5 rounded-md border border-slate-200 px-2.5 py-1.5 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
              >
                <KeyRound size={14} />
                {getToken() ? 'Token Set' : 'Set API Token'}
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
                  notify(tokenInput.trim() ? 'API token saved' : 'API token cleared', 'info')
                }}
                className="rounded bg-slate-900 px-3 py-1 font-medium text-white hover:bg-slate-800 dark:bg-sky-700"
              >
                Save Token
              </button>
            </div>
          )}

          <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6">
            <div key={location.pathname} className="animate-fade-in">
              {children}
            </div>
          </main>
        </div>
      </div>
    </div>
  )
}
