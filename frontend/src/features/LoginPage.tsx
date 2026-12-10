import { useState, type FormEvent } from 'react'
import { useMutation, useQuery } from '@tanstack/react-query'
import { Eye, EyeOff, KeyRound, Lock, ShieldCheck } from 'lucide-react'
import { api, setToken } from '../lib/api'
import { ErrorBanner, Spinner } from '../components/Ui'
import { useToast } from '../components/Toast'

export function LoginPage({
  onAuthenticated,
}: {
  onAuthenticated: () => void
}) {
  const { notify } = useToast()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPw, setShowPw] = useState(false)
  const [showPat, setShowPat] = useState(false)
  const [patInput, setPatInput] = useState('')

  const statusQuery = useQuery({
    queryKey: ['auth-status'],
    queryFn: api.authStatus,
    retry: 1,
  })

  const isBootstrap = statusQuery.data ? !statusQuery.data.has_users : false

  const authMut = useMutation({
    mutationFn: async () => {
      if (isBootstrap) {
        return await api.bootstrap(username.trim(), password)
      }
      return await api.login(username.trim(), password)
    },
    onSuccess: (session) => {
      setToken(session.access_token)
      notify(`Signed in as ${session.user.username} (${session.user.role})`, 'success')
      onAuthenticated()
    },
  })

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!username.trim() || password.length < 8) return
    authMut.mutate()
  }

  function onPatSubmit(e: FormEvent) {
    e.preventDefault()
    if (!patInput.trim()) return
    setToken(patInput.trim())
    notify('Access token saved', 'info')
    onAuthenticated()
  }

  return (
    <div className="flex min-h-screen flex-col items-center justify-center bg-slate-50 px-4 dark:bg-slate-950">
      <div className="animate-slide-up w-full max-w-md rounded-xl border border-slate-200 bg-white p-7 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center gap-2.5">
          <span className="rounded-md bg-slate-900 px-2 py-1 text-xs font-bold text-white dark:bg-sky-600">
            VE
          </span>
          <span className="text-lg font-semibold tracking-tight text-slate-900 dark:text-slate-100">
            VE Intelligence
          </span>
        </div>

        <h1 className="mt-5 text-xl font-semibold text-slate-900 dark:text-slate-100">
          {isBootstrap ? 'Create Initial Admin Account' : 'Sign in to your workspace'}
        </h1>
        <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">
          {isBootstrap
            ? 'No users exist in this database yet. Set up the first administrator account.'
            : 'Internal Lead Research & Company Verification Console'}
        </p>

        {statusQuery.isError && (
          <div className="mt-4">
            <ErrorBanner
              message={`Backend unreachable (${statusQuery.error.message}). If using Render free tier, wait a few seconds for cold start and retry.`}
              onRetry={() => void statusQuery.refetch()}
            />
          </div>
        )}

        {!showPat ? (
          <form onSubmit={onSubmit} className="mt-5 space-y-4">
            <div>
              <label
                htmlFor="login-username"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300"
              >
                Username
              </label>
              <input
                id="login-username"
                type="text"
                required
                minLength={2}
                autoComplete="username"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
                placeholder="e.g. alice"
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:border-sky-600 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
              />
            </div>

            <div>
              <label
                htmlFor="login-password"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300"
              >
                Password
              </label>
              <div className="relative mt-1">
                <input
                  id="login-password"
                  type={showPw ? 'text' : 'password'}
                  required
                  minLength={8}
                  autoComplete={isBootstrap ? 'new-password' : 'current-password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 8 characters"
                  className="w-full rounded-md border border-slate-300 bg-white py-2 pl-3 pr-9 text-sm focus:border-sky-600 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
                />
                <button
                  type="button"
                  aria-label={showPw ? 'Hide password' : 'Show password'}
                  onClick={() => setShowPw(!showPw)}
                  className="absolute right-2.5 top-2.5 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200"
                >
                  {showPw ? <EyeOff size={15} /> : <Eye size={15} />}
                </button>
              </div>
            </div>

            {authMut.isError && (
              <div
                role="alert"
                className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700 dark:border-red-900 dark:bg-red-950/60 dark:text-red-300"
              >
                {authMut.error.message}
              </div>
            )}

            <button
              type="submit"
              disabled={authMut.isPending || statusQuery.isLoading}
              className="flex w-full items-center justify-center gap-2 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-sky-700 dark:hover:bg-sky-600"
            >
              {authMut.isPending ? (
                <Spinner size={15} />
              ) : isBootstrap ? (
                <ShieldCheck size={15} />
              ) : (
                <Lock size={15} />
              )}
              {isBootstrap ? 'Create Admin & Sign In' : 'Sign In'}
            </button>
          </form>
        ) : (
          <form onSubmit={onPatSubmit} className="mt-5 space-y-4">
            <div>
              <label
                htmlFor="pat-token"
                className="block text-xs font-medium text-slate-700 dark:text-slate-300"
              >
                Personal Access Token
              </label>
              <input
                id="pat-token"
                type="password"
                required
                value={patInput}
                onChange={(e) => setPatInput(e.target.value)}
                placeholder="Paste CLI-generated Bearer token"
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:border-sky-600 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
            <button
              type="submit"
              className="flex w-full items-center justify-center gap-2 rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 dark:bg-sky-700"
            >
              <KeyRound size={15} />
              Continue with Token
            </button>
          </form>
        )}

        <div className="mt-5 border-t border-slate-100 pt-4 text-center dark:border-slate-800">
          <button
            type="button"
            onClick={() => setShowPat(!showPat)}
            className="text-xs font-medium text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200"
          >
            {showPat ? 'Back to username & password sign in' : 'Use Personal Access Token instead'}
          </button>
        </div>
      </div>
    </div>
  )
}
