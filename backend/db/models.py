from __future__ import annotations

from datetime import datetime, timezone

from backend.db.database import Base
from sqlalchemy import JSON, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class InvestigationORM(Base):
    __tablename__ = "investigations"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    company_name: Mapped[str] = mapped_column(String(255), index=True)
    country: Mapped[str] = mapped_column(String(100))
    sector: Mapped[str] = mapped_column(String(255))
    dataset_pack: Mapped[str] = mapped_column(String(64))
    currency: Mapped[str] = mapped_column(String(8))
    period_label: Mapped[str] = mapped_column(String(128))
    status: Mapped[str] = mapped_column(String(64), index=True)
    last_analyzed: Mapped[str] = mapped_column(String(64))
    summary_tag: Mapped[str] = mapped_column(String(512))
    is_negative_control: Mapped[bool] = mapped_column(Boolean, default=False)

    # Metrics stored as JSON + key scalars
    metrics_json: Mapped[dict] = mapped_column(JSON)
    monthly_cashflows_json: Mapped[list] = mapped_column(JSON)
    network_nodes_json: Mapped[list] = mapped_column(JSON)
    network_edges_json: Mapped[list] = mapped_column(JSON)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)

    transactions: Mapped[list[TransactionORM]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )
    invoices: Mapped[list[InvoiceReconciliationORM]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )
    signals: Mapped[list[BehavioralSignalORM]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )
    evidence_items: Mapped[list[EvidenceORM]] = relationship(
        back_populates="investigation", cascade="all, delete-orphan"
    )
    credit_memo: Mapped[CreditMemoORM | None] = relationship(
        back_populates="investigation", cascade="all, delete-orphan", uselist=False
    )


class TransactionORM(Base):
    __tablename__ = "transactions"

    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), index=True)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigations.id", ondelete="CASCADE"), index=True
    )
    timestamp: Mapped[str] = mapped_column(String(64), index=True)
    counterparty: Mapped[str] = mapped_column(String(255), index=True)
    narration: Mapped[str] = mapped_column(Text)
    payment_method: Mapped[str] = mapped_column(String(32))
    debit: Mapped[float] = mapped_column(Float, default=0.0)
    credit: Mapped[float] = mapped_column(Float, default=0.0)
    running_balance: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(8))
    resolution_status: Mapped[str] = mapped_column(String(64))
    resolved_entity: Mapped[str] = mapped_column(String(255))
    resolution_method: Mapped[str] = mapped_column(String(64))
    resolution_confidence: Mapped[float] = mapped_column(Float, default=1.0)
    evidence_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    related_transaction_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    is_circular: Mapped[bool] = mapped_column(Boolean, default=False)
    is_internal_transfer: Mapped[bool] = mapped_column(Boolean, default=False)

    investigation: Mapped[InvestigationORM] = relationship(back_populates="transactions")


class InvoiceReconciliationORM(Base):
    __tablename__ = "invoice_reconciliations"

    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), index=True)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigations.id", ondelete="CASCADE"), index=True
    )
    counterparty: Mapped[str] = mapped_column(String(255))
    invoice_date: Mapped[str] = mapped_column(String(64))
    invoice_amount: Mapped[float] = mapped_column(Float)
    bank_matched_amount: Mapped[float] = mapped_column(Float)
    difference: Mapped[float] = mapped_column(Float)
    currency: Mapped[str] = mapped_column(String(8))
    status: Mapped[str] = mapped_column(String(64))
    linked_transaction_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    notes: Mapped[str] = mapped_column(Text)
    gst_or_tax_ref: Mapped[str | None] = mapped_column(String(128), nullable=True)
    adjustment_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)

    investigation: Mapped[InvestigationORM] = relationship(back_populates="invoices")


class BehavioralSignalORM(Base):
    __tablename__ = "behavioral_signals"

    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), index=True)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigations.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(32))
    calculated_value: Mapped[str] = mapped_column(String(255))
    methodology: Mapped[str] = mapped_column(Text)
    affected_transaction_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    evidence_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    review_status: Mapped[str] = mapped_column(String(64))
    explanation: Mapped[str] = mapped_column(Text)

    investigation: Mapped[InvestigationORM] = relationship(back_populates="signals")


class EvidenceORM(Base):
    __tablename__ = "evidence"

    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    id: Mapped[str] = mapped_column(String(64), index=True)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigations.id", ondelete="CASCADE"), index=True
    )
    company_name: Mapped[str] = mapped_column(String(255))
    type: Mapped[str] = mapped_column(String(64))
    severity: Mapped[str] = mapped_column(String(32))
    related_transaction_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    related_invoice_ids_json: Mapped[list] = mapped_column(JSON, default=list)
    calculated_amount: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String(8))
    methodology: Mapped[str] = mapped_column(String(255))
    parameters_json: Mapped[dict] = mapped_column(JSON, default=dict)
    detected_at: Mapped[str] = mapped_column(String(64))
    review_status: Mapped[str] = mapped_column(String(64), index=True)
    summary: Mapped[str] = mapped_column(Text)
    analyst_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(128), nullable=True)
    reviewed_at: Mapped[str | None] = mapped_column(String(64), nullable=True)

    investigation: Mapped[InvestigationORM] = relationship(back_populates="evidence_items")


class CreditMemoORM(Base):
    __tablename__ = "credit_memos"

    pk: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("investigations.id", ondelete="CASCADE"), unique=True
    )
    prepared_at: Mapped[str] = mapped_column(String(64))
    analyst_name: Mapped[str] = mapped_column(String(255))
    recommendation: Mapped[str] = mapped_column(Text)
    verification_json: Mapped[dict] = mapped_column(JSON)
    sections_json: Mapped[list] = mapped_column(JSON)
    analyst_notes: Mapped[str] = mapped_column(Text)

    investigation: Mapped[InvestigationORM] = relationship(back_populates="credit_memo")


class AuditLogORM(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(64), index=True)
    entity_id: Mapped[str] = mapped_column(String(64), index=True)
    investigation_id: Mapped[str] = mapped_column(String(64), index=True)
    action: Mapped[str] = mapped_column(String(64))
    previous_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    actor: Mapped[str] = mapped_column(String(128))
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class EvalRunORM(Base):
    __tablename__ = "eval_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    generated_at: Mapped[str] = mapped_column(String(64))
    report_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
