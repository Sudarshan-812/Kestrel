from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


CurrencyCode = Literal["INR", "USD"]
DatasetPack = Literal["India Pack", "Global Pack"]
InvestigationStatus = Literal["Review Required", "Cleared", "Escalated", "In Progress"]
ResolutionStatus = Literal["Resolved", "Needs Review", "Unresolved", "Internal Transfer"]
PaymentMethod = Literal[
    "UPI",
    "NEFT",
    "IMPS",
    "RTGS",
    "NACH",
    "ACH",
    "Wire",
    "Stripe Settlement",
    "Card",
]
EvidenceSeverity = Literal["Critical", "Warning", "Info", "Cleared"]
ReviewStatus = Literal["Detected", "Needs Review", "Cleared"]
ReconciliationStatus = Literal["Matched", "Partial", "Unmatched", "Needs Review"]
ResolutionMethodLabel = Literal[
    "Deterministic Rule",
    "Entity Alias Table",
    "LLM Fallback (Verified)",
    "Unresolved",
]


# --- Canonical Engine Schemas (Internal Precision with Decimal) ---


class CanonicalTransaction(BaseModel):
    txn_id: str
    timestamp: str
    raw_narration: str
    payment_method: PaymentMethod
    debit: Decimal = Decimal("0.00")
    credit: Decimal = Decimal("0.00")
    running_balance: Decimal = Decimal("0.00")
    currency: CurrencyCode
    account_id: str = "PRIMARY"


class CanonicalInvoice(BaseModel):
    invoice_id: str
    counterparty_raw: str
    invoice_date: str
    amount: Decimal
    tax_amount: Decimal = Decimal("0.00")
    source: Literal["GSTR1", "GSTR2B", "GSTR3B", "STRIPE", "QUICKBOOKS"]
    direction: Literal["OUTWARD", "INWARD"] = "OUTWARD"
    currency: CurrencyCode = "INR"
    gst_or_tax_ref: str | None = None


class CanonicalLedger(BaseModel):
    company_name: str
    country: str
    sector: str
    dataset_pack: DatasetPack
    currency: CurrencyCode
    period_label: str
    transactions: list[CanonicalTransaction]
    invoices: list[CanonicalInvoice]
    monthly_debt_service: Decimal = Decimal("0.00")
    gstr3b_outward_total: Decimal | None = None
    gstr2b_itc_total: Decimal | None = None
    gstr3b_itc_claimed: Decimal | None = None


# --- Frontend-Aligned API Response Schemas (1:1 with src/types/kestrel.ts) ---


class TransactionRecordSchema(CamelModel):
    id: str
    investigation_id: str
    timestamp: str
    counterparty: str
    narration: str
    payment_method: PaymentMethod
    debit: float
    credit: float
    running_balance: float
    currency: CurrencyCode
    resolution_status: ResolutionStatus
    resolved_entity: str
    resolution_method: ResolutionMethodLabel
    resolution_confidence: float = 1.0
    evidence_ids: list[str] = Field(default_factory=list)
    related_transaction_ids: list[str] = Field(default_factory=list)
    is_circular: bool = False
    is_internal_transfer: bool = False


class PositionSchema(CamelModel):
    x: float
    y: float


class NetworkNodeSchema(CamelModel):
    id: str
    label: str
    role: Literal[
        "Subject",
        "Counterparty",
        "Logistics",
        "Shell Suspect",
        "Settlement",
        "Tax Authority",
    ]
    inflow: float
    outflow: float
    risk_tag: Literal["Circular", "Review", "Normal"] = "Normal"
    position: PositionSchema


class NetworkEdgeSchema(CamelModel):
    id: str
    source: str
    target: str
    transaction_id: str
    amount: float
    currency: CurrencyCode
    timestamp: str
    classification: Literal["normal", "suspicious", "circular", "internal"]
    label: str | None = None


class NetworkGraphResponse(CamelModel):
    investigation_id: str
    nodes: list[NetworkNodeSchema]
    edges: list[NetworkEdgeSchema]


class InvoiceReconciliationSchema(CamelModel):
    id: str
    investigation_id: str
    counterparty: str
    invoice_date: str
    invoice_amount: float
    bank_matched_amount: float
    difference: float
    currency: CurrencyCode
    status: ReconciliationStatus
    linked_transaction_ids: list[str] = Field(default_factory=list)
    notes: str
    gst_or_tax_ref: str | None = None
    adjustment_reason: str | None = None


class BehavioralSignalSchema(CamelModel):
    id: str
    investigation_id: str
    name: str
    category: Literal[
        "Balance Continuity",
        "NACH / EMI Bounce",
        "Cash Stuffing",
        "Round-Number Spike",
        "Seasonality",
        "Internal Transfer",
    ]
    severity: EvidenceSeverity
    calculated_value: str
    methodology: str
    affected_transaction_ids: list[str] = Field(default_factory=list)
    evidence_ids: list[str] = Field(default_factory=list)
    review_status: ReviewStatus
    explanation: str


class EvidenceRecordSchema(CamelModel):
    id: str
    investigation_id: str
    company_name: str
    type: Literal[
        "Circular Flow",
        "Reconciliation Mismatch",
        "Balance Discontinuity",
        "Liquidity Anomaly",
        "NACH / ACH Bounce",
        "Seasonal Control",
    ]
    severity: EvidenceSeverity
    related_transaction_ids: list[str] = Field(default_factory=list)
    related_invoice_ids: list[str] = Field(default_factory=list)
    calculated_amount: float
    currency: CurrencyCode
    methodology: str
    parameters: dict[str, str] = Field(default_factory=dict)
    detected_at: str
    review_status: ReviewStatus
    summary: str
    analyst_note: str | None = None
    reviewed_by: str | None = None
    reviewed_at: str | None = None


class EvidenceReviewPatch(CamelModel):
    review_status: ReviewStatus
    analyst_note: str | None = None
    reviewed_by: str = "R. Deshmukh"


class MemoVerificationSummarySchema(CamelModel):
    verified_references: int
    invalid_references: int
    unsupported_claims: int
    pending_human_review: int
    verification_status: Literal[
        "VERIFIED",
        "PARTIAL",
        "FAILED",
        "PENDING_HUMAN_REVIEW",
    ] = "PENDING_HUMAN_REVIEW"


class MemoSectionSchema(CamelModel):
    id: str
    title: str
    paragraphs: list[str]


class CreditMemoSchema(CamelModel):
    investigation_id: str
    prepared_at: str
    analyst_name: str
    recommendation: str
    verification: MemoVerificationSummarySchema
    sections: list[MemoSectionSchema]
    analyst_notes: str


class MonthlyCashflowPointSchema(CamelModel):
    month: str
    inflows: float
    outflows: float
    reported_turnover: float


class InvestigationMetricsSchema(CamelModel):
    reported_turnover: float
    verified_bank_inflows: float
    net_operating_cashflow: float
    estimated_dscr: float
    headline_dscr: float
    adjusted_dscr: float
    flagged_volume: float
    reconciliation_coverage: float
    transaction_count: int
    findings_count: int


class InvestigationSummarySchema(CamelModel):
    id: str
    company_name: str
    country: str
    sector: str
    dataset_pack: DatasetPack
    currency: CurrencyCode
    period_label: str
    status: InvestigationStatus
    last_analyzed: str
    summary_tag: str
    is_negative_control: bool = False
    metrics: InvestigationMetricsSchema


class InvestigationCaseSchema(InvestigationSummarySchema):
    monthly_cashflows: list[MonthlyCashflowPointSchema]
    transactions: list[TransactionRecordSchema]
    network_nodes: list[NetworkNodeSchema]
    network_edges: list[NetworkEdgeSchema]
    reconciliation: list[InvoiceReconciliationSchema]
    behavioral_signals: list[BehavioralSignalSchema]
    evidence: list[EvidenceRecordSchema]
    credit_memo: CreditMemoSchema


class PaginatedTransactionsResponse(CamelModel):
    items: list[TransactionRecordSchema]
    total: int
    page: int
    page_size: int
    total_pages: int


class WorkspaceActivityPointSchema(CamelModel):
    date: str
    transactions_analyzed: int
    findings_flagged: int


class FindingsDistributionPointSchema(CamelModel):
    category: str
    count: int
    color: str


class WorkspaceSummarySchema(CamelModel):
    companies_analyzed: int
    transactions_processed: int
    findings_requiring_review: int
    reconciliation_exceptions: int


class OverviewResponse(CamelModel):
    summary: WorkspaceSummarySchema
    activity_series: list[WorkspaceActivityPointSchema]
    findings_distribution: list[FindingsDistributionPointSchema]
    recent_investigations: list[InvestigationSummarySchema]
    recent_evidence: list[EvidenceRecordSchema]


class DetectorBenchmarkSchema(CamelModel):
    detector: str
    true_positives: int
    false_positives: int
    false_negatives: int
    true_negatives: int
    precision: float
    recall: float
    f1: float


class EvaluationReportSchema(CamelModel):
    run_id: str
    generated_at: str
    total_cases: int
    clean_cases: int
    seasonal_negative_controls: int
    planted_anomaly_cases: int
    clean_seasonal_fpr: float
    citation_faithfulness_rate: float
    p50_latency_ms: float
    p95_latency_ms: float
    p99_latency_ms: float
    tier0_regex_pct: float
    tier1_fuzzy_pct: float
    tier2_llm_pct: float
    avg_llm_cost_usd_per_file: float
    detectors: list[DetectorBenchmarkSchema]
