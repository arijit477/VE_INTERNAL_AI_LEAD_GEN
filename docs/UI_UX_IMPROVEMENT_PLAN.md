# VE Intelligence — UI/UX Audit & Professional Redesign Plan

## 1. Executive Audit: Current Flaws Found in Code

An inspection of `frontend/src/styles.css`, `frontend/index.html`, `frontend/src/components/Layout.tsx`, and `frontend/src/features/*.tsx` uncovered **9 concrete UI/UX defects** impacting visual polish, dark mode, responsiveness, and workflow usability:

### Critical (P0 — Broken Styling & Behavior)
1. **Dark Mode Toggle is Non-Functional for Tailwind Utilities** (`frontend/src/styles.css` + `Layout.tsx`)
   - `Layout.tsx` toggles `.dark` on a wrapper `<div>`, and all pages use `dark:bg-slate-950`, `dark:text-slate-100`, etc.
   - However, Tailwind CSS v4 defaults `dark:` to `@media (prefers-color-scheme: dark)` unless `@custom-variant dark (&:where(.dark, .dark *));` is declared in `styles.css`. Clicking **Dark theme** currently does nothing to Tailwind-styled pages when the OS is in light mode.
2. **Legacy Phase 1 CSS Collides with Tailwind v4 Layout** (`frontend/src/styles.css`)
   - `styles.css` still contains unlayered Phase 1 rules (`header`, `aside`, `main`, `nav a`, `button`, `strong, small { display: block }`, `@media(max-width:700px)`).
   - `strong, small { display: block }` forces inline `<strong>` labels (e.g., `Coverage gaps:`, `Discovery:`, `Title:`) onto separate lines.
   - Unlayered `header`, `button`, and `nav` rules override Tailwind spacing/flex utilities.
3. **Live Research Uses 4-Second Polling Instead of SSE** (`frontend/src/features/ResearchPage.tsx`)
   - The backend exposes a real-time authenticated SSE stream (`GET /api/v1/research/{job_id}/events` with `Last-Event-ID` replay), but `ResearchPage.tsx` polls `GET /api/v1/research/{job_id}` every 4 seconds and does not display agent-level statuses or evidence counts.

### High Priority (P1 — Usability & Enterprise Polish)
4. **Global Search Dead-End** (`Layout.tsx`)
   - Typing into the top-bar search input only filters `LeadsPage` and `CompaniesPage` if you are already on those routes. On `Overview`, `Risk Review`, or `Reports`, typing gives zero feedback.
5. **No Mutation Feedback / Toast System** (`LeadsPage.tsx`, `ResearchPage.tsx`, `RiskReviewPage.tsx`, `CompanyIntelPage.tsx`)
   - Actions like queueing a lead, importing CSV rows, retrying/cancelling a job, resolving a risk flag, or downloading a PDF lack non-blocking toast confirmations or inline progress states.
6. **Missing Table Pagination, Sorting, & Score/Freshness Columns** (`LeadsPage.tsx`, `CompaniesPage.tsx`)
   - `LeadsPage` fetches a flat 100-row slice without pagination controls, and omits company freshness and score badges directly in the inbox table.
7. **Raw `div` Chart Instead of Accessible Recharts** (`OverviewPage.tsx`)
   - `OverviewPage` renders daily intake as bare `<div>` bars without hover tooltips, axis ticks, or a tabular toggle.
8. **No Inline Report Preview** (`ReportsPage.tsx`, `CompanyIntelPage.tsx`)
   - Users must download `.md` or `.json` files to inspect report contents instead of previewing structured Markdown/JSON in a modal or split pane.
9. **Mobile Sidebar Layout Cramping** (`Layout.tsx`)
   - On viewports `< 768px`, the fixed `w-56` / `w-16` sidebar squeezes `<main>` instead of collapsing into an accessible slide-over drawer.

---

## 2. Reference Design Systems & Theme Direction

To match **enterprise B2B intelligence tools** (inspired by **Linear**, **Stripe Dashboard**, **Vercel**, and **Vanta**):

- **Aesthetic Philosophy**: High-signal, low-noise, analytical clarity. Crisp `1px` hairline borders, subtle surface elevation, zero decorative gradients or oversized hero banners.
- **Typography**: `Inter` (loaded cleanly or system-ui stack) with `font-variant-numeric: tabular-nums` on all scores, timestamps, quotas, and table columns so numbers align vertically.
- **Color System (Neutral Slate + Deep Navy + Cobalt/Sky Accent)**:

| Token | Light Mode | Dark Mode | Usage |
| --- | --- | --- | --- |
| `--bg-canvas` | `#F8FAFC` (`slate-50`) | `#090D16` | Page background |
| `--bg-surface` | `#FFFFFF` | `#111827` (`gray-900`) | Cards, tables, drawers |
| `--bg-subtle` | `#F1F5F9` (`slate-100`) | `#1E293B` (`slate-800`) | Table headers, hover rows |
| `--border-hairline` | `#E2E8F0` (`slate-200`) | `#1F2937` (`gray-800`) | 1px card/table dividers |
| `--ink-primary` | `#0F172A` (`slate-900`) | `#F8FAFC` (`slate-50`) | Headings, primary data |
| `--ink-muted` | `#64748B` (`slate-500`) | `#94A3B8` (`slate-400`) | Metadata, timestamps |
| `--accent-primary` | `#1D4ED8` (`blue-700`) | `#38BDF8` (`sky-400`) | Primary CTAs, active tabs |
| `--status-good` | `#047857` on `#ECFDF5` | `#34D399` on `#064E3B` | `COMPLETED`, `FOUND`, `priority_lead` |
| `--status-warn` | `#B45309` on `#FFFBEB` | `#FBBF24` on `#451A03` | `NEEDS_REVIEW`, `PARTIAL`, `AMBIGUOUS` |
| `--status-risk` | `#B91C1C` on `#FEF2F2` | `#F87171` on `#450A0A` | `FAILED`, `critical`, `escalation` |

---

## 3. Page-by-Page Redesign Blueprint

1. **App Shell (`Layout.tsx`)**
   - Add `@custom-variant dark (&:where(.dark, .dark *));` in `styles.css` and remove all legacy Phase 1 CSS rules.
   - Convert global search into a **Command/Quick-Jump bar** (`Ctrl+K` / `/`) that queries leads & companies and lets you jump directly to `/companies/:id` or `/research/:jobId` from anywhere.
   - Show current signed-in **user role badge** (`admin`, `analyst`, `sales`, `read-only`) from `/api/v1/auth/me` next to the token button, and disable write buttons with a tooltip for `read-only` users.
   - Responsive mobile drawer for `< 768px`.

2. **Overview (`OverviewPage.tsx`)**
   - Replace bare `div` bars with **Recharts** (`ResponsiveContainer`, `BarChart`, `XAxis`, `YAxis`, `Tooltip`) using `tabular-nums` and an accessible data-table toggle.
   - Add clickable KPI cards that deep-link to filtered views (e.g., clicking **Needs Review** opens `/leads?status=NEEDS_REVIEW`).

3. **Lead Inbox (`LeadsPage.tsx`)**
   - Add client/server pagination (`offset`/`limit`), sortable columns, inline URL/country Zod validation, and collapsible "New Lead / CSV Import" drawer so the inbox table stays front-and-center.
   - Add **Freshness** and **Score** summary pills per row.

4. **Live Research (`ResearchPage.tsx`)**
   - Connect to `GET /api/v1/research/{job_id}/events` via streaming `fetch` (supporting `Authorization: Bearer ...` and `Last-Event-ID` reconnect) for instant event updates without 4s polling lag.
   - Show a 6-agent status grid (`A1 Website`, `A2 Registry`, `A3 Reputation`, `A4 Business`, `A5 Risk`, `A6 Opportunities`) + live evidence counter.

5. **Company Intelligence (`CompanyIntelPage.tsx`)**
   - Upgrade **Three-Score Cards** with radial/linear progress gauges and explicit `"Unknown (Insufficient Coverage)"` states.
   - Make the **Evidence Drawer** a sticky slide-over panel with copyable URL, content hash, expiry date, and provider quality badge.
   - Add **Inline Report Preview** modal (Markdown / JSON) alongside one-click PDF download.

6. **Risk Review & Opportunities (`RiskReviewPage.tsx`, `OpportunitiesPage.tsx`)**
   - Add match-confidence filter and audit note input when resolving/dismissing a risk flag.
   - Group opportunities by `Explicit Need` vs `Inferred Hypothesis` with copyable discovery questions for sales calls.

---

## 4. Implementation Roadmap

| Phase | Scope | Key Files |
| --- | --- | --- |
| **UX-1 (P0)** | Fix `styles.css` (remove legacy collisions, add `@custom-variant dark`), add `tabular-nums`, fix inline `strong` tags | `frontend/src/styles.css`, `frontend/index.html` |
| **UX-2 (P1)** | Wire SSE streaming on `ResearchPage`, add Toast notifications, role badge from `/auth/me`, mobile drawer | `Layout.tsx`, `ResearchPage.tsx`, `components/Toast.tsx` |
| **UX-3 (P1)** | Install `recharts`, upgrade `OverviewPage` chart, add pagination & collapsible intake drawer on `LeadsPage`, inline report preview | `OverviewPage.tsx`, `LeadsPage.tsx`, `ReportsPage.tsx`, `CompanyIntelPage.tsx` |
| **UX-4 (P2)** | Add Playwright E2E suite covering login token, lead submission, live research, evidence drawer, risk resolution, and PDF export | `frontend/tests/e2e/*.spec.ts` |
