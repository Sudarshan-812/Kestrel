# Kestrel Architectural Decisions (`docs/DECISIONS.md`)

## 1. Bounded Temporal DFS vs. `nx.simple_cycles`
- **Decision:** Implemented a bounded temporal DFS (`circular_graph.py`) over `NetworkX.MultiDiGraph` constrained to `2 <= hops <= 4`, `0 < dt <= 72h`, `0.85x <= amt_{i+1}/amt_i <= 1.02x`, and materiality >= ₹50,000 / $1,000.
- **Rejected Approach:** `nx.simple_cycles` enumerates all elementary cycles exponentially on dense B2B graphs and flags unrelated multi-month supplier-customer round trips.

## 2. `decimal.Decimal` Precision vs. IEEE-754 `float`
- **Decision:** All monetary ingestion (`parse_decimal`), running-balance continuity checks, reconciliation tolerances, and DSCR calculations use `decimal.Decimal` quantized to `0.01` (`ROUND_HALF_UP`).
- **Rejected Approach:** Raw Python `float` introduces binary rounding drift (e.g., `0.1 + 0.2 != 0.3`), which causes false positives on `prev_balance + credit - debit == curr_balance` continuity checks.

## 3. Hybrid 3-Tier Entity Resolution with Hash Caching
- **Decision:** Tier 0 deterministic regex (`UPI`, `RTGS`, `NEFT`, `IMPS`, `NACH`, `ACH`, `STRIPE`) -> Tier 1 RapidFuzz (`WRatio >= 86`) against invoice counterparties + merchant dictionary -> Tier 2 batched LLM fallback cached by SHA-256 of normalized narration.
- **Rejected Approach:** Sending every bank narration to an LLM adds latency, non-determinism, and linear token cost per statement. Across the 60-case benchmark, Tier 0 + Tier 1 resolve 100% of standard rails at $0.00 LLM cost.

## 4. Tolerance-Aware Invoice Reconciliation (TDS & Gateway Fees)
- **Decision:** Reconcile outward invoices against non-circular bank credits within `[-3, +30]` days, supporting 1-to-3 partial-payment subset sums and explicit tolerances for Indian TDS (`1%`, `2%`, `3%`, `10%`) and Stripe fees (`2.9% + $0.30`).
- **Rejected Approach:** Exact-amount matching flags legitimate Indian B2B and SaaS businesses as `Partial` or `Unmatched`, inflating false positives on clean seasonal controls.

## 5. Deterministic Citation Verifier & Zero-Key Local Mode
- **Decision:** Any LLM-generated Credit Memo is checked by `citation_verifier.py` for `[TXN-*]`, `[INV-*]`, and `[EVD-*]` existence and adjacent monetary accuracy within `0.01`. If invalid citations remain after one retry (or if no LLM key is configured), the engine falls back to `build_deterministic_memo`.
- **Rejected Approach:** Unverified LLM narrative generation risks hallucinated transaction IDs or altered currency figures in underwriting committee memos.

## 6. SQLite (`aiosqlite`) Default + PostgreSQL Compatibility
- **Decision:** Async SQLAlchemy 2.0 defaults to local `sqlite+aiosqlite:///./kestrel.db` and in-memory LRU cache when `DATABASE_URL` / `REDIS_URL` are unset, while remaining drop-in compatible with PostgreSQL + Redis in production.
- **Rejected Approach:** Requiring Docker Compose, Postgres, and Redis just to run unit tests or local demos creates unnecessary friction.
