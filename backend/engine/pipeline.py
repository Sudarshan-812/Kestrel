from __future__ import annotations

import re
from datetime import datetime, timezone
from decimal import Decimal

from backend.engine.behavioral_signals import detect_behavioral_signals
from backend.engine.circular_graph import detect_circular_flows
from backend.engine.entity_resolution import resolve_entities
from backend.engine.llm_client import LLMClient
from backend.engine.metrics import compute_financial_metrics
from backend.engine.reconciliation import reconcile_invoices
from backend.memo.generator import generate_credit_memo
from backend.schemas.kestrel import (
    CanonicalLedger,
    EvidenceRecordSchema,
    InvestigationCaseSchema,
    InvestigationStatus,
    TransactionRecordSchema,
)


def _slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


async def run_forensic_pipeline(
    *,
    ledger: CanonicalLedger,
    investigation_id: str | None = None,
    is_negative_control: bool = False,
    llm_client: LLMClient | None = None,
) -> tuple[InvestigationCaseSchema, dict[str, float]]:
    """
    Full deterministic forensic pipeline:
      ingest -> resolve -> graph -> reconcile -> signals -> evidence -> metrics -> memo
    """
    inv_id = investigation_id or _slugify(ledger.company_name)
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    # 1. Hybrid Entity Resolution
    resolved_txns, tier_pcts = await resolve_entities(
        company_name=ledger.company_name,
        transactions=ledger.transactions,
        invoices=ledger.invoices,
        llm_client=llm_client,
    )

    # 2. Bounded Temporal Circular-Trading Detector
    circular_loops, network_nodes, network_edges, circular_txn_ids = detect_circular_flows(
        company_name=ledger.company_name,
        resolved_txns=resolved_txns,
        currency=ledger.currency,
    )

    # 3. Tolerance-Aware Invoice-to-Bank Reconciliation
    reconciliation, gst_notes = reconcile_invoices(
        investigation_id=inv_id,
        invoices=ledger.invoices,
        resolved_txns=resolved_txns,
        circular_txn_ids=circular_txn_ids,
        gstr3b_outward_total=ledger.gstr3b_outward_total,
        gstr2b_itc_total=ledger.gstr2b_itc_total,
        gstr3b_itc_claimed=ledger.gstr3b_itc_claimed,
    )

    # 4. Behavioral & Liquidity Signals
    signals, signal_meta = detect_behavioral_signals(
        investigation_id=inv_id,
        resolved_txns=resolved_txns,
        reconciliation=reconciliation,
        currency=ledger.currency,
    )

    # 5. Build Evidence Registry
    evidence: list[EvidenceRecordSchema] = []
    txn_to_evd: dict[str, list[str]] = {}

    def link_txn_evd(tids: list[str], eid: str) -> None:
        for tid in tids:
            txn_to_evd.setdefault(tid, []).append(eid)

    for idx, loop in enumerate(circular_loops, start=1):
        evd_id = f"EVD-{inv_id[:3].upper()}-C{idx:02d}"
        related_invs = [
            r.id
            for r in reconciliation
            if any(tid in loop.txn_ids for tid in r.linked_transaction_ids)
        ]
        ev = EvidenceRecordSchema(
            id=evd_id,
            investigation_id=inv_id,
            company_name=ledger.company_name,
            type="Circular Flow",
            severity="Critical",
            related_transaction_ids=loop.txn_ids,
            related_invoice_ids=related_invs,
            calculated_amount=float(loop.inflated_volume),
            currency=ledger.currency,
            methodology="Bounded Temporal DFS (2-4 hops, <= 72h, 0.85x-1.02x amount)",
            parameters={
                "hopPath": " -> ".join(loop.hop_path),
                "elapsedHours": f"{loop.elapsed_hours}h",
                "minLeg": f"{loop.min_amount:,.2f}",
                "maxLeg": f"{loop.max_amount:,.2f}",
            },
            detected_at=now_iso,
            review_status="Needs Review",
            summary=(
                f"{len(loop.txn_ids)}-hop circular transfer ({' -> '.join(loop.hop_path)}) "
                f"totaling {ledger.currency} {loop.inflated_volume:,.2f} gross leg volume in {loop.elapsed_hours}h."
            ),
        )
        evidence.append(ev)
        link_txn_evd(loop.txn_ids, evd_id)

    # Reconciliation mismatch evidence
    mismatch_invs = [r for r in reconciliation if r.status in {"Unmatched", "Partial", "Needs Review"}]
    if mismatch_invs:
        evd_id = f"EVD-{inv_id[:3].upper()}-R01"
        total_diff = sum(r.difference for r in mismatch_invs)
        linked_tids = sorted({tid for r in mismatch_invs for tid in r.linked_transaction_ids})
        ev = EvidenceRecordSchema(
            id=evd_id,
            investigation_id=inv_id,
            company_name=ledger.company_name,
            type="Reconciliation Mismatch",
            severity="Critical" if len(mismatch_invs) >= 2 and total_diff > 0 else "Warning",
            related_transaction_ids=linked_tids,
            related_invoice_ids=[r.id for r in mismatch_invs],
            calculated_amount=round(total_diff, 2),
            currency=ledger.currency,
            methodology="Tolerance-Aware Invoice-to-Bank Deterministic Matching",
            parameters={
                "exceptionCount": str(len(mismatch_invs)),
                "gstNotes": "; ".join(gst_notes) if gst_notes else "None",
            },
            detected_at=now_iso,
            review_status="Needs Review",
            summary=(
                f"{len(mismatch_invs)} invoice exception(s) with {ledger.currency} {total_diff:,.2f} "
                "uncollected or review-flagged variance."
            ),
        )
        evidence.append(ev)
        link_txn_evd(linked_tids, evd_id)

    # Convert behavioral signals to evidence records
    for sig in signals:
        if sig.category == "Balance Continuity":
            evd_id = f"EVD-{inv_id[:3].upper()}-B01"
            ev_type = "Balance Discontinuity"
            amt = float(signal_meta.get("balance_discontinuity_gap", Decimal("0.00")))
        elif sig.category == "NACH / EMI Bounce":
            evd_id = f"EVD-{inv_id[:3].upper()}-N01"
            ev_type = "NACH / ACH Bounce"
            amt = 0.0
        elif sig.category == "Seasonality":
            evd_id = f"EVD-{inv_id[:3].upper()}-S01"
            ev_type = "Seasonal Control"
            amt = 0.0
        else:
            evd_id = f"EVD-{inv_id[:3].upper()}-L{len(evidence) + 1:02d}"
            ev_type = "Liquidity Anomaly"
            amt = float(signal_meta.get("internal_transfer_total", Decimal("0.00")))

        sig.evidence_ids.append(evd_id)
        evidence.append(
            EvidenceRecordSchema(
                id=evd_id,
                investigation_id=inv_id,
                company_name=ledger.company_name,
                type=ev_type,  # type: ignore[arg-type]
                severity=sig.severity,
                related_transaction_ids=sig.affected_transaction_ids,
                related_invoice_ids=[],
                calculated_amount=amt,
                currency=ledger.currency,
                methodology=sig.methodology,
                parameters={"calculatedValue": sig.calculated_value},
                detected_at=now_iso,
                review_status=sig.review_status,
                summary=sig.explanation,
            )
        )
        link_txn_evd(sig.affected_transaction_ids, evd_id)

    # 6. Build TransactionRecordSchema list
    loop_related_map: dict[str, list[str]] = {}
    for loop in circular_loops:
        for tid in loop.txn_ids:
            loop_related_map[tid] = [x for x in loop.txn_ids if x != tid]

    tx_schemas: list[TransactionRecordSchema] = []
    for r in resolved_txns:
        t = r.txn
        is_circ = t.txn_id in circular_txn_ids
        ev_ids = txn_to_evd.get(t.txn_id, [])
        res_status = r.resolution_status
        if is_circ or (ev_ids and any(e.severity in {"Critical", "Warning"} for e in evidence if e.id in ev_ids)):
            if not r.is_internal_transfer:
                res_status = "Needs Review"

        tx_schemas.append(
            TransactionRecordSchema(
                id=t.txn_id,
                investigation_id=inv_id,
                timestamp=t.timestamp,
                counterparty=r.counterparty,
                narration=t.raw_narration,
                payment_method=t.payment_method,
                debit=float(t.debit),
                credit=float(t.credit),
                running_balance=float(t.running_balance),
                currency=t.currency,
                resolution_status=res_status,
                resolved_entity=r.resolved_entity,
                resolution_method=r.resolution_method,
                resolution_confidence=r.confidence,
                evidence_ids=ev_ids,
                related_transaction_ids=loop_related_map.get(t.txn_id, []),
                is_circular=is_circ,
                is_internal_transfer=r.is_internal_transfer,
            )
        )

    # 7. Compute Financial Metrics
    adverse_findings = sum(1 for e in evidence if e.review_status != "Cleared")
    metrics, monthly_cashflows = compute_financial_metrics(
        resolved_txns=resolved_txns,
        invoices=ledger.invoices,
        reconciliation=reconciliation,
        circular_loops=circular_loops,
        circular_txn_ids=circular_txn_ids,
        monthly_debt_service=ledger.monthly_debt_service,
        findings_count=max(adverse_findings, len(evidence)),
    )

    # 8. Determine Overall Investigation Status & Summary Tag
    has_balance_break = any(e.type == "Balance Discontinuity" for e in evidence)
    has_critical = any(e.severity == "Critical" and e.review_status != "Cleared" for e in evidence)
    if has_balance_break and len(mismatch_invs) >= 2:
        inv_status: InvestigationStatus = "Escalated"
    elif has_critical or adverse_findings > 0:
        inv_status = "Review Required"
    else:
        inv_status = "Cleared"

    if circular_loops:
        summary_tag = f"{len(circular_loops[0].txn_ids)}-hop circular flow detected ({ledger.currency} {metrics.flagged_volume:,.0f})"
    elif has_balance_break:
        summary_tag = "Balance discontinuity & uncollected invoice exceptions detected"
    elif is_negative_control or inv_status == "Cleared":
        summary_tag = "Negative control — seasonal inflows & statutory TDS verified"
    else:
        summary_tag = f"{adverse_findings} investigative finding(s) flagged for review"

    # 9. Credit Memo + Citation Verifier
    credit_memo = await generate_credit_memo(
        investigation_id=inv_id,
        company_name=ledger.company_name,
        period_label=ledger.period_label,
        currency=ledger.currency,
        metrics=metrics,
        transactions=tx_schemas,
        reconciliation=reconciliation,
        signals=signals,
        evidence=evidence,
        is_negative_control=is_negative_control,
        llm_client=llm_client,
    )

    case = InvestigationCaseSchema(
        id=inv_id,
        company_name=ledger.company_name,
        country=ledger.country,
        sector=ledger.sector,
        dataset_pack=ledger.dataset_pack,
        currency=ledger.currency,
        period_label=ledger.period_label,
        status=inv_status,
        last_analyzed=now_iso,
        summary_tag=summary_tag,
        is_negative_control=is_negative_control,
        metrics=metrics,
        monthly_cashflows=monthly_cashflows,
        transactions=tx_schemas,
        network_nodes=network_nodes,
        network_edges=network_edges,
        reconciliation=reconciliation,
        behavioral_signals=signals,
        evidence=evidence,
        credit_memo=credit_memo,
    )
    return case, tier_pcts
