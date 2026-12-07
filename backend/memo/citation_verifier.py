from __future__ import annotations

import re
from decimal import Decimal

from backend.schemas.kestrel import (
    CreditMemoSchema,
    EvidenceRecordSchema,
    InvoiceReconciliationSchema,
    MemoVerificationSummarySchema,
    TransactionRecordSchema,
)

CITATION_RE = re.compile(r"\[((?:TXN|INV|EVD)-[A-Z0-9-]+)\]")
AMOUNT_NEAR_RE = re.compile(
    r"(?:₹|\$|INR|USD)\s*([\d,]+(?:\.\d{1,2})?)",
    re.IGNORECASE,
)


def verify_memo_citations(
    *,
    memo: CreditMemoSchema,
    transactions: list[TransactionRecordSchema],
    invoices: list[InvoiceReconciliationSchema],
    evidence: list[EvidenceRecordSchema],
) -> MemoVerificationSummarySchema:
    """
    Deterministically verify every [TXN-*], [INV-*], and [EVD-*] citation
    and adjacent monetary amounts against underlying investigation records.
    """
    txn_map = {t.id: t for t in transactions}
    inv_map = {i.id: i for i in invoices}
    evd_map = {e.id: e for e in evidence}

    verified_refs = 0
    invalid_refs = 0
    unsupported_claims = 0

    for section in memo.sections:
        for para in section.paragraphs:
            matches = list(CITATION_RE.finditer(para))
            for m in matches:
                ref_id = m.group(1)
                record_amounts: list[Decimal] = []

                if ref_id in txn_map:
                    t = txn_map[ref_id]
                    record_amounts = [
                        Decimal(str(t.debit)),
                        Decimal(str(t.credit)),
                        Decimal(str(t.running_balance)),
                    ]
                    verified_refs += 1
                elif ref_id in inv_map:
                    i = inv_map[ref_id]
                    record_amounts = [
                        Decimal(str(i.invoice_amount)),
                        Decimal(str(i.bank_matched_amount)),
                        Decimal(str(i.difference)),
                    ]
                    verified_refs += 1
                elif ref_id in evd_map:
                    e = evd_map[ref_id]
                    record_amounts = [Decimal(str(e.calculated_amount))]
                    verified_refs += 1
                else:
                    invalid_refs += 1
                    continue

                # Check any currency amount immediately preceding/following the citation (within 40 chars)
                start = max(0, m.start() - 40)
                end = min(len(para), m.end() + 40)
                window = para[start:end]
                for amt_m in AMOUNT_NEAR_RE.finditer(window):
                    raw_num = amt_m.group(1).replace(",", "")
                    try:
                        cited_amt = Decimal(raw_num)
                    except Exception:
                        continue
                    # Only flag if the window has a single clear reference and amount mismatches all record amounts
                    if len(matches) == 1 and record_amounts:
                        if not any(abs(cited_amt - r_amt) <= Decimal("0.01") for r_amt in record_amounts):
                            unsupported_claims += 1

    pending_review = sum(1 for e in evidence if e.review_status != "Cleared")

    if invalid_refs > 0:
        status = "FAILED"
    elif unsupported_claims > 0:
        status = "PARTIAL"
    elif pending_review > 0:
        status = "PENDING_HUMAN_REVIEW"
    else:
        status = "VERIFIED"

    return MemoVerificationSummarySchema(
        verified_references=verified_refs,
        invalid_references=invalid_refs,
        unsupported_claims=unsupported_claims,
        pending_human_review=pending_review,
        verification_status=status,
    )
