from __future__ import annotations

import json

import pytest
from httpx import ASGITransport, AsyncClient

from backend.db.database import AsyncSessionLocal, init_db
from backend.db.seed import seed_flagship_cases
from backend.main import app


@pytest.fixture
async def client():
    await init_db()
    async with AsyncSessionLocal() as session:
        await seed_flagship_cases(session)
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.mark.asyncio
async def test_health_and_overview(client: AsyncClient) -> None:
    h = await client.get("/api/v1/health")
    assert h.status_code == 200
    assert h.json()["status"] == "ok"

    ov = await client.get("/api/v1/overview")
    assert ov.status_code == 200
    data = ov.json()
    assert data["summary"]["companiesAnalyzed"] >= 3
    assert len(data["recentInvestigations"]) >= 3


@pytest.mark.asyncio
async def test_investigations_crud_and_subresources(client: AsyncClient) -> None:
    lst = await client.get("/api/v1/investigations")
    assert lst.status_code == 200
    ids = {item["id"] for item in lst.json()}
    assert {"apex-traders", "monsoon-agro-inputs", "northstar-saas-llc"} <= ids

    apex = await client.get("/api/v1/investigations/apex-traders")
    assert apex.status_code == 200
    assert apex.json()["metrics"]["flaggedVolume"] == 4200000.0

    txns = await client.get("/api/v1/investigations/apex-traders/transactions?q=TXN-001")
    assert txns.status_code == 200
    assert txns.json()["total"] == 1

    net = await client.get("/api/v1/investigations/apex-traders/network")
    assert net.status_code == 200
    assert any(e["classification"] == "circular" for e in net.json()["edges"])

    recon = await client.get("/api/v1/investigations/apex-traders/reconciliation")
    assert recon.status_code == 200
    assert len(recon.json()) >= 4

    sigs = await client.get("/api/v1/investigations/apex-traders/signals")
    assert sigs.status_code == 200

    memo = await client.get("/api/v1/investigations/apex-traders/memo")
    assert memo.status_code == 200
    assert memo.json()["verification"]["invalidReferences"] == 0

    regen = await client.post("/api/v1/investigations/apex-traders/memo/regenerate")
    assert regen.status_code == 200


@pytest.mark.asyncio
async def test_evidence_review_override_and_evaluations(client: AsyncClient) -> None:
    ev_list = await client.get("/api/v1/evidence")
    assert ev_list.status_code == 200
    items = ev_list.json()
    assert len(items) > 0
    target_id = items[0]["id"]

    patch = await client.patch(
        f"/api/v1/evidence/{target_id}/review",
        json={
            "reviewStatus": "Cleared",
            "analystNote": "Verified supporting lorry receipts.",
            "reviewedBy": "R. Deshmukh",
        },
    )
    assert patch.status_code == 200
    assert patch.json()["reviewStatus"] == "Cleared"
    assert patch.json()["analystNote"] == "Verified supporting lorry receipts."

    eval_resp = await client.get("/api/v1/evaluations")
    assert eval_resp.status_code == 200
    assert eval_resp.json()["totalCases"] == 60


@pytest.mark.asyncio
async def test_multipart_upload_analyze_endpoint(client: AsyncClient) -> None:
    bank_csv = (
        "txn_id,date,narration,debit,credit,running_balance\n"
        'TXN-U1,10-08-2026 10:00,"NEFT/HDFC001/ACME INFRA/INV-99",0,"5,00,000.00","5,00,000.00"\n'
    ).encode("utf-8")
    inv_json = json.dumps(
        {
            "invoices": [
                {
                    "invoice_id": "INV-99",
                    "counterparty": "Acme Infra",
                    "invoice_date": "08-08-2026",
                    "amount": "5,00,000.00",
                }
            ]
        }
    ).encode("utf-8")

    resp = await client.post(
        "/api/v1/investigations/analyze",
        data={
            "company_name": "Test Upload Co",
            "sector": "Manufacturing",
            "country": "India",
            "dataset_pack": "India Pack",
            "monthly_debt_service": "50000",
        },
        files={
            "bank_file": ("bank.csv", bank_csv, "text/csv"),
            "invoice_file": ("invoices.json", inv_json, "application/json"),
        },
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["companyName"] == "Test Upload Co"
    assert body["metrics"]["verifiedBankInflows"] == 500000.0
