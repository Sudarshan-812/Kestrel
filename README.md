# Kestrel — Financial Forensics & Underwriting Intelligence

**Clarity in every transaction.**

Kestrel is a deterministic financial forensics and underwriting intelligence platform built for fintech analysts, credit underwriters, financial investigators, and risk teams.

## Repository Structure

```
kestrel/
├── backend/                  # FastAPI service & deterministic forensics engine
│   ├── adapters/             # India Pack (CSV/PDF/GSTR) & Global Pack (CSV/Plaid/Stripe/QB)
│   ├── engine/               # Entity resolution, temporal circular graph, reconciliation, signals, metrics
│   ├── memo/                 # Evidence-grounded memo generator & deterministic citation verifier
│   ├── api/                  # REST API routes (/api/v1/*)
│   ├── db/                   # Async SQLAlchemy 2.0 models, session & flagship seeder
│   ├── schemas/              # Pydantic v2 models aligned 1:1 with frontend TypeScript
│   ├── main.py               # FastAPI entrypoint
│   └── config.py             # pydantic-settings configuration
├── frontend/                 # Next.js 16 (App Router) + TypeScript + Tailwind CSS v4
│   ├── public/
│   └── src/
│       ├── app/              # Marketing site + Workbench routes
│       ├── components/       # UI, charts, @xyflow/react graph, drawers, memo
│       ├── data/             # Synthetic fallback types/reference
│       ├── hooks/            # React data hooks
│       ├── lib/              # Typed FastAPI client & formatters
│       └── types/            # Strict TypeScript interfaces
├── synthetic/                # Modular synthetic data generators, scenarios, ground truth & exports
├── tests/                    # unit/, integration/, adversarial/, property/ pytest suites
├── evals/                    # 60-case benchmark harness, datasets, metrics & reports
└── docs/                     # DECISIONS.md, DATASET_METHODOLOGY.md, BENCHMARK.md, LIMITATIONS.md
```

## Running Locally

### 1. Backend (FastAPI)
```powershell
cd c:\Users\mrsud\kestrel
.\backend\.venv\Scripts\uvicorn backend.main:app --reload --port 8000
```

### 2. Frontend (Next.js)
```powershell
cd c:\Users\mrsud\kestrel\frontend
npm run dev
```

### 3. Tests & 60-Case Benchmark
```powershell
cd c:\Users\mrsud\kestrel
.\backend\.venv\Scripts\pytest -v tests
.\backend\.venv\Scripts\python -m evals.run_benchmark
```
