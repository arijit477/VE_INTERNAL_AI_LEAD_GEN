import { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, NavLink, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { Layout } from './components/Layout'
import { ToastProvider } from './components/Toast'
import { PageLoader } from './components/Ui'
import { OverviewPage } from './features/OverviewPage'
import { LeadsPage } from './features/LeadsPage'
import { ResearchPage } from './features/ResearchPage'
import { CompaniesPage } from './features/CompaniesPage'
import { CompanyIntelPage } from './features/CompanyIntelPage'
import { RiskReviewPage } from './features/RiskReviewPage'
import { OpportunitiesPage } from './features/OpportunitiesPage'
import { ReportsPage } from './features/ReportsPage'
import { ProvidersPage } from './features/ProvidersPage'
import { AdminPage } from './features/AdminPage'
import { HealthPage } from './features/HealthPage'
import { LoginPage } from './features/LoginPage'
import { api, getToken, setToken } from './lib/api'
import './styles.css'

const queryClient = new QueryClient()

function App() {
  const [searchQuery, setSearchQuery] = useState('')
  const [hasToken, setHasToken] = useState(() => Boolean(getToken()))

  const meQuery = useQuery({
    queryKey: ['auth-me'],
    queryFn: api.me,
    enabled: hasToken,
    retry: false,
  })

  if (!hasToken) {
    return (
      <LoginPage
        onAuthenticated={() => {
          setHasToken(true)
          void queryClient.invalidateQueries()
        }}
      />
    )
  }

  if (meQuery.isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 dark:bg-slate-950">
        <PageLoader label="Verifying session…" />
      </div>
    )
  }

  if (meQuery.isError || !meQuery.data) {
    setToken('')
    return (
      <LoginPage
        onAuthenticated={() => {
          setHasToken(true)
          void queryClient.invalidateQueries()
        }}
      />
    )
  }

  return (
    <Layout
      user={meQuery.data}
      searchQuery={searchQuery}
      onSearchChange={setSearchQuery}
      onSignedOut={() => {
        setHasToken(false)
        queryClient.clear()
      }}
    >
      <Routes>
        <Route path="/" element={<OverviewPage />} />
        <Route path="/leads" element={<LeadsPage searchQuery={searchQuery} />} />
        <Route path="/research" element={<ResearchPage />} />
        <Route path="/research/:jobId" element={<ResearchPage />} />
        <Route path="/companies" element={<CompaniesPage searchQuery={searchQuery} />} />
        <Route path="/companies/:companyId" element={<CompanyIntelPage />} />
        <Route path="/risk" element={<RiskReviewPage />} />
        <Route path="/opportunities" element={<OpportunitiesPage />} />
        <Route path="/reports" element={<ReportsPage />} />
        <Route path="/providers" element={<ProvidersPage />} />
        <Route path="/admin" element={<AdminPage />} />
        <Route path="/health" element={<HealthPage />} />
        <Route
          path="*"
          element={
            <div className="space-y-2">
              <h1 className="text-xl font-semibold">Page unavailable</h1>
              <NavLink to="/" className="text-sm text-sky-700 hover:underline">
                Return to Overview
              </NavLink>
            </div>
          }
        />
      </Routes>
    </Layout>
  )
}

createRoot(document.getElementById('root')!).render(
  <QueryClientProvider client={queryClient}>
    <ToastProvider>
      <BrowserRouter>
        <App />
      </BrowserRouter>
    </ToastProvider>
  </QueryClientProvider>
)
