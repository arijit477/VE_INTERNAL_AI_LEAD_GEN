import { useState, type FormEvent } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { api } from '../lib/api'
import { EmptyState, ErrorBanner, LoadingSkeleton, Spinner, StatusBadge } from '../components/Ui'
import { useToast } from '../components/Toast'

const PAGE_SIZE = 20

export function LeadsPage({ searchQuery }: { searchQuery: string }) {
  const qc = useQueryClient()
  const { notify } = useToast()
  const [showForm, setShowForm] = useState(true)
  const [statusFilter, setStatusFilter] = useState('')
  const [page, setPage] = useState(0)
  const [companyName, setCompanyName] = useState('')
  const [website, setWebsite] = useState('')
  const [country, setCountry] = useState('')
  const [regNum, setRegNum] = useState('')
  const [inquiry, setInquiry] = useState('')
  const [formError, setFormError] = useState('')

  const leadsQuery = useQuery({
    queryKey: ['leads'],
    queryFn: () => api.leads(0, 100),
    retry: false,
  })

  const createMutation = useMutation({
    mutationFn: api.submitLead,
    onSuccess: (res) => {
      setCompanyName('')
      setWebsite('')
      setCountry('')
      setRegNum('')
      setInquiry('')
      setFormError('')
      notify(`Lead queued (Job ${res.job_id.slice(0, 8)}…)`, 'success')
      void qc.invalidateQueries({ queryKey: ['leads'] })
      void qc.invalidateQueries({ queryKey: ['overview'] })
    },
    onError: (err) => {
      notify(err.message, 'error')
    },
  })

  function onSubmit(e: FormEvent) {
    e.preventDefault()
    if (!companyName.trim()) {
      setFormError('Company name is required.')
      return
    }
    if (website.trim() && !/^https?:\/\/.+\..+/i.test(website.trim())) {
      setFormError('Website must be a valid http(s) URL with a public domain.')
      return
    }
    if (country.trim() && !/^[A-Za-z]{2}$/.test(country.trim())) {
      setFormError('Country must be a 2-letter ISO code (e.g., GB, US, DE).')
      return
    }
    setFormError('')
    createMutation.mutate({
      company_name: companyName.trim(),
      website: website.trim() || undefined,
      country: country.trim().toUpperCase() || undefined,
      registration_number: regNum.trim() || undefined,
      inquiry_summary: inquiry.trim() || undefined,
    })
  }

  async function onCsvUpload(file: File | undefined) {
    if (!file) return
    const text = await file.text()
    const lines = text.split(/\r?\n/).filter((l) => l.trim())
    if (lines.length < 2) {
      notify('CSV must include a header row and at least one data row.', 'error')
      return
    }
    const headers = lines[0].split(',').map((h) => h.trim().toLowerCase())
    let submitted = 0
    for (const line of lines.slice(1, 21)) {
      const cols = line.split(',').map((c) => c.trim())
      const row: Record<string, string> = {}
      headers.forEach((h, i) => {
        if (cols[i]) row[h] = cols[i]
      })
      if (!row.company_name) continue
      try {
        await api.submitLead({
          company_name: row.company_name,
          website: row.website || undefined,
          country: row.country || undefined,
          registration_number: row.registration_number || undefined,
          inquiry_summary: row.inquiry_summary || undefined,
        })
        submitted++
      } catch {
        // skip invalid rows
      }
    }
    notify(`Imported ${submitted} lead(s) from CSV.`, 'success')
    void qc.invalidateQueries({ queryKey: ['leads'] })
  }

  const filtered = (leadsQuery.data ?? []).filter((lead) => {
    const q = searchQuery.toLowerCase()
    const matchesSearch =
      !q ||
      lead.company_name.toLowerCase().includes(q) ||
      (lead.website ?? '').toLowerCase().includes(q)
    const matchesStatus = !statusFilter || lead.status === statusFilter
    return matchesSearch && matchesStatus
  })

  const totalPages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE))
  const safePage = Math.min(page, totalPages - 1)
  const pageRows = filtered.slice(safePage * PAGE_SIZE, (safePage + 1) * PAGE_SIZE)

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-2xl font-semibold tracking-tight">Lead Inbox</h1>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowForm(!showForm)}
            className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900"
          >
            {showForm ? 'Hide Intake Form' : 'New Lead'}
          </button>
          <label className="cursor-pointer rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900">
            Import CSV
            <input
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => void onCsvUpload(e.target.files?.[0])}
            />
          </label>
        </div>
      </div>

      {showForm && (
        <form
          onSubmit={onSubmit}
          className="grid gap-3 rounded-lg border border-slate-200 bg-white p-4 md:grid-cols-6 dark:border-slate-800 dark:bg-slate-900"
        >
          <input
            required
            value={companyName}
            onChange={(e) => setCompanyName(e.target.value)}
            placeholder="Company name *"
            aria-label="Company name"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-sm md:col-span-2 dark:border-slate-700 dark:bg-slate-800"
          />
          <input
            value={website}
            onChange={(e) => setWebsite(e.target.value)}
            placeholder="https://company.example.org"
            aria-label="Website"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-sm md:col-span-2 dark:border-slate-700 dark:bg-slate-800"
          />
          <input
            value={country}
            onChange={(e) => setCountry(e.target.value)}
            placeholder="Country (GB/US)"
            aria-label="Country"
            maxLength={2}
            className="rounded border border-slate-300 px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
          <input
            value={regNum}
            onChange={(e) => setRegNum(e.target.value)}
            placeholder="Reg # (optional)"
            aria-label="Registration number"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
          <input
            value={inquiry}
            onChange={(e) => setInquiry(e.target.value)}
            placeholder="Inbound inquiry summary (optional)"
            aria-label="Inquiry summary"
            className="rounded border border-slate-300 px-2.5 py-1.5 text-sm md:col-span-5 dark:border-slate-700 dark:bg-slate-800"
          />
          <button
            type="submit"
            disabled={createMutation.isPending}
            className="inline-flex items-center justify-center gap-1.5 rounded bg-slate-900 px-4 py-1.5 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50 dark:bg-sky-700"
          >
            {createMutation.isPending && <Spinner size={14} />}
            {createMutation.isPending ? 'Queueing…' : 'Queue Lead'}
          </button>
          {(formError || createMutation.isError) && (
            <div className="md:col-span-6 text-xs text-red-600 dark:text-red-400">
              {formError || createMutation.error?.message}
            </div>
          )}
        </form>
      )}

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <select
            aria-label="Filter by status"
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value)
              setPage(0)
            }}
            className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-900"
          >
            <option value="">All statuses</option>
            {[
              'RECEIVED',
              'QUEUED',
              'RESOLVING',
              'RESEARCHING',
              'VERIFYING',
              'COMPLETED',
              'PARTIAL',
              'NEEDS_REVIEW',
              'FAILED',
              'CANCELLED',
            ].map((st) => (
              <option key={st} value={st}>
                {st}
              </option>
            ))}
          </select>
          <span className="tabular-nums text-xs text-slate-500">
            {filtered.length} lead(s)
          </span>
        </div>

        {totalPages > 1 && (
          <div className="flex items-center gap-2 text-xs">
            <button
              type="button"
              disabled={safePage === 0}
              onClick={() => setPage(Math.max(0, safePage - 1))}
              className="rounded border border-slate-300 px-2.5 py-1 disabled:opacity-40 dark:border-slate-700"
            >
              Prev
            </button>
            <span className="tabular-nums text-slate-500">
              Page {safePage + 1} / {totalPages}
            </span>
            <button
              type="button"
              disabled={safePage >= totalPages - 1}
              onClick={() => setPage(Math.min(totalPages - 1, safePage + 1))}
              className="rounded border border-slate-300 px-2.5 py-1 disabled:opacity-40 dark:border-slate-700"
            >
              Next
            </button>
          </div>
        )}
      </div>

      {leadsQuery.isLoading ? (
        <LoadingSkeleton rows={5} />
      ) : leadsQuery.isError ? (
        <ErrorBanner
          message={leadsQuery.error.message}
          onRetry={() => void leadsQuery.refetch()}
        />
      ) : pageRows.length === 0 ? (
        <EmptyState
          title="No matching leads"
          detail="Adjust your filters or submit a new lead above."
        />
      ) : (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 bg-slate-50 text-xs text-slate-500 dark:border-slate-800 dark:bg-slate-800/50">
              <tr>
                <th className="px-4 py-2.5">Company</th>
                <th className="px-4 py-2.5">Country</th>
                <th className="px-4 py-2.5">Source</th>
                <th className="px-4 py-2.5">Status</th>
                <th className="px-4 py-2.5">Received</th>
                <th className="px-4 py-2.5">Links</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {pageRows.map((lead) => (
                <tr key={lead.id} className="hover:bg-slate-50/70 dark:hover:bg-slate-800/40">
                  <td className="px-4 py-2.5">
                    <div className="font-medium">{lead.company_name}</div>
                    <div className="text-xs text-slate-500">{lead.website ?? 'No website'}</div>
                  </td>
                  <td className="px-4 py-2.5 text-xs">{lead.country ?? '—'}</td>
                  <td className="px-4 py-2.5 text-xs uppercase">{lead.source}</td>
                  <td className="px-4 py-2.5">
                    <StatusBadge status={lead.status} />
                  </td>
                  <td className="tabular-nums px-4 py-2.5 text-xs text-slate-500">
                    {new Date(lead.created_at).toLocaleString()}
                  </td>
                  <td className="px-4 py-2.5 text-xs space-x-3">
                    <Link
                      to={`/research/${lead.job_id}`}
                      className="font-medium text-sky-700 hover:underline dark:text-sky-400"
                    >
                      Research
                    </Link>
                    <Link
                      to={`/companies/${lead.company_id}`}
                      className="font-medium text-slate-700 hover:underline dark:text-slate-300"
                    >
                      Profile
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
