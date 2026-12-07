from __future__ import annotations

import re
from abc import ABC, abstractmethod
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from backend.schemas.kestrel import CanonicalLedger


def parse_decimal(raw: str | int | float | Decimal | None) -> Decimal:
    """Parse comma-formatted or currency-prefixed numeric strings into Decimal(0.01)."""
    if raw is None:
        return Decimal("0.00")
    if isinstance(raw, Decimal):
        return raw.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if isinstance(raw, (int, float)):
        return Decimal(str(raw)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    cleaned = re.sub(r"[₹$,\s]", "", str(raw).strip())
    if not cleaned or cleaned in {"-", "—", "NA", "N/A", "null"}:
        return Decimal("0.00")
    try:
        return Decimal(cleaned).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation:
        return Decimal("0.00")


class IngestionAdapter(ABC):
    """Abstract adapter normalizing bank & invoice payloads into a CanonicalLedger."""

    @abstractmethod
    def parse(
        self,
        *,
        company_name: str,
        country: str,
        sector: str,
        bank_bytes: bytes,
        bank_filename: str,
        invoice_bytes: bytes | None = None,
        invoice_filename: str | None = None,
        monthly_debt_service: Decimal = Decimal("0.00"),
    ) -> CanonicalLedger:
        raise NotImplementedError
