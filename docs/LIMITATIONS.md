# Known Limitations & Epistemic Boundaries (`docs/LIMITATIONS.md`)

1. **Investigative Signals, Not Fraud Verdicts**: All circular-flow, reconciliation, and behavioral flags are deterministic investigative indicators (`Detected`, `Needs Review`, `Cleared`). Commercial substance (e.g., genuine sub-contracting or back-to-back trade) must be verified by a human analyst.
2. **Single-Entity Bank Statement Visibility**: When counterparty bank statements are unavailable, intermediate hops (such as `TXN-002` in Apex Traders) rely on RTGS/NEFT trail metadata rather than direct counterparty ledger confirmation.
3. **Text-Based PDF Parsing**: `IndiaPackAdapter` parses text-based bank PDFs via `pdfplumber`; scanned image-only PDFs require OCR preprocessing before ingestion.
4. **Zero-Key Local Mode**: Without `ANTHROPIC_API_KEY` or `GEMINI_API_KEY`, Tier-2 entity resolution falls back to `Unresolved` and Credit Memos use the deterministic grounded template.
5. **Synthetic Demonstration Scope**: All preloaded figures and 60-case benchmark metrics are derived from synthetic data (`synthetic/`).
