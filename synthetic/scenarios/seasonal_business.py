from __future__ import annotations

import random

from backend.schemas.kestrel import CanonicalLedger
from synthetic.generators.bank_statement import build_clean_bank_ledger


def generate_seasonal_business_ledger(idx: int, rng: random.Random) -> CanonicalLedger:
    """Generate a clean seasonal agricultural negative-control ledger."""
    ledger, _ = build_clean_bank_ledger(idx, rng, seasonal=True)
    return ledger
