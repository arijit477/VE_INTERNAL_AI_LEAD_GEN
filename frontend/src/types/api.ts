export interface Actor {
  id: string
  username: string
  role: 'admin' | 'analyst' | 'sales' | 'read-only'
}

export interface AuthStatus {
  has_users: boolean
}

export interface AuthSession {
  access_token: string
  token_type: string
  user: Actor
}

export interface OverviewMetrics {
  total_leads: number
  completed: number
  pending: number
  needs_review: number
  high_opportunity: number
  recent_jobs: Array<{
    job_id: string
    lead_id: string
    company_id: string
    company_name: string
    status: string
    created_at: string
  }>
  daily_series: Array<{
    day: string
    leads: number
  }>
}

export interface Lead {
  id: string
  company_id: string
  job_id: string
  company_name: string
  website: string | null
  business_email: string | null
  country: string | null
  registration_number: string | null
  inquiry_summary: string | null
  crm_external_id: string | null
  source: string
  status: string
  received_at: string | null
  created_at: string
}

export interface LeadSubmission {
  company_name: string
  website?: string
  business_email?: string
  country?: string
  registration_number?: string
  inquiry_summary?: string
}

export interface ResearchEvent {
  id: number
  kind: string
  message: string
  created_at: string
}

export interface ResearchJob {
  id: string
  lead_id: string
  status: string
  accepted_at: string | null
  created_at: string
  events: ResearchEvent[]
}

export interface CompanySummary {
  id: string
  name: string
  domain: string | null
  country: string | null
  created_at: string
  latest_verification_score: number | null
  latest_risk_score: number | null
  latest_opportunity_score: number | null
  latest_routing: string | null
}

export interface EvidenceRecord {
  id: string
  job_id: string
  provider: string
  source_url: string
  final_url: string
  source_type: string
  title: string
  retrieval_time: string
  bounded_excerpt: string
  quality: string
  access_status: string
  expiry: string | null
}

export interface RegistryRecord {
  id: string
  provider: string
  country: string | null
  outcome: string
  registration_number: string | null
  legal_name: string | null
  status: string | null
  incorporation_date: string | null
  registered_address: string | null
  match_confidence: number
  source_url: string | null
  retrieved_at: string
}

export interface ClaimRecord {
  id: string
  field: string
  normalized_value: string | null
  status: string
  rationale: string
  extraction_model: string
  created_at: string
}

export interface RiskFlagRecord {
  id: string
  job_id: string
  company_id: string
  company_name?: string
  rule_id: string
  rule_version: string
  severity: 'critical' | 'high' | 'medium' | 'low' | 'info'
  title: string
  explanation: string
  remediation: string
  escalate: boolean
  resolution_status: 'open' | 'resolved' | 'dismissed'
  observed_at: string
}

export interface OpportunityRecord {
  id: string
  job_id: string
  company_id: string
  company_name?: string
  service_slug: string
  service_name: string
  priority: 'high' | 'medium' | 'low'
  is_explicit_need: boolean
  rationale: string
  discovery_questions: string[]
  uncertainty: string
  created_at: string
}

export interface ScorecardRecord {
  id: string
  version: number
  scoring_version: string
  verification_score: number | null
  risk_score: number | null
  opportunity_score: number | null
  coverage_ratio: number
  routing: string
  rationale: {
    routing_reason?: string
    coverage_gaps?: string[]
  }
  created_at: string
}

export interface CompanyIntelligence {
  company: {
    id: string
    name: string
    domain: string | null
    country: string | null
    created_at: string
  }
  evidence: EvidenceRecord[]
  registry_records: RegistryRecord[]
  claims: ClaimRecord[]
  risk_flags: RiskFlagRecord[]
  opportunities: OpportunityRecord[]
  latest_scorecard: ScorecardRecord | null
  latest_report: {
    id: string
    version: number
    report_version: string
    created_at: string
  } | null
}

export interface ReportSummary {
  id: string
  job_id: string
  company_id: string
  company_name: string
  version: number
  report_version: string
  routing: string
  verification_score: number | null
  risk_score: number | null
  opportunity_score: number | null
  created_at: string
}

export interface ProviderUsageRow {
  provider: string
  monthly_limit: number
  used: number
  reserved: number
  remaining: number
  cache_hits: number
  rate_limits: number
  blocked: number
  healthy: boolean
}

export interface AdminOverview {
  users: Array<{
    id: string
    username: string
    role: string
    active: boolean
    created_at: string
  }>
  service_catalogue: Array<{
    slug: string
    name: string
    description: string
    active: boolean
  }>
  config: {
    free_only: boolean
    llm_provider: string
    ollama_model: string | null
    search_credits_per_job: number
    firecrawl_pages_per_job: number
    tavily_monthly_limit: number
    firecrawl_monthly_limit: number
    companies_house_configured: boolean
    crm_sandbox_configured: boolean
  }
}
