# Kestrel — Financial Forensics & Underwriting Intelligence

**Clarity in every transaction.**

Kestrel is a financial forensics and underwriting intelligence platform designed for fintech analysts, credit underwriters, financial investigators, and risk teams.

## Core Architectural Principles

- **Deterministic financial calculations**: Turnover, DSCR estimates, running-balance continuity, and invoice-to-bank reconciliation are computed deterministically.
- **Evidence-backed indicators**: Every risk indicator originates from explicit rules and is traceable to underlying transaction IDs and invoice records.
- **Constrained LLM role**: Language models are restricted to entity-resolution fallbacks and evidence-grounded narrative synthesis—never independent risk scoring.
- **Synthetic demonstration phase**: The current frontend runs exclusively on centralized synthetic mock data (`frontend/src/data/mock/kestrelData.ts`) and is architected for future FastAPI integration.

## Tech Stack

- Next.js 16 (App Router) + React 19 + TypeScript (`strict: true`)
- Tailwind CSS v4
- Lucide React icons
- Recharts for financial charts
- `@xyflow/react` for interactive directed transaction networks
- React Hook Form + Zod for frontend validation

## Running Locally

```bash
cd frontend
npm install --legacy-peer-deps
npm run dev
```

Open `http://localhost:3000` in your browser.

## Routes

- `/` — Public landing page
- `/product` — India Pack & Global Pack capabilities
- `/methodology` — Deterministic rules & constrained LLM architecture
- `/demo` — Preloaded synthetic investigation scenarios
- `/app` — Financial Intelligence Overview
- `/app/investigations` — Investigations directory & upload validation modal
- `/app/investigations/[id]` — Flagship Investigation Detail (Overview, Transactions, Network Graph, Reconciliation, Behavioral Signals, Evidence, Credit Memo)
- `/app/evidence` — Central Evidence Registry
- `/app/settings` — Workspace & Data Source settings
