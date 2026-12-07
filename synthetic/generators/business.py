from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class SyntheticBusinessProfile:
    company_name: str
    country: str
    sector: str
    dataset_pack: str
    currency: str


SECTORS_INDIA = [
    "Wholesale & Industrial Distribution",
    "Agricultural Inputs & Seed Distribution",
    "Precision Engineering & Components",
    "Textiles & Apparel Trading",
    "Pharmaceuticals Distribution",
]


def generate_business_profile(idx: int, rng: random.Random, *, seasonal: bool = False) -> SyntheticBusinessProfile:
    sector = (
        "Agricultural Inputs & Seed Distribution"
        if seasonal
        else SECTORS_INDIA[idx % len(SECTORS_INDIA)]
    )
    prefix = "Seasonal" if seasonal else "Clean"
    return SyntheticBusinessProfile(
        company_name=f"Synthetic {prefix} Co {idx}",
        country="India",
        sector=sector,
        dataset_pack="India Pack",
        currency="INR",
    )
