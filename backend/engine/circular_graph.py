from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

import networkx as nx
from backend.config import get_settings
from backend.engine.entity_resolution import ResolvedTransaction, normalize_entity_text
from backend.schemas.kestrel import (
    CurrencyCode,
    NetworkEdgeSchema,
    NetworkNodeSchema,
    PositionSchema,
)
from rapidfuzz import fuzz

INTERMEDIARY_HINT_RE = re.compile(
    r"(?:RTGS|NEFT|IMPS)/[A-Z0-9]+/(?P<src>[A-Z0-9\s]+?)\s+TO\s+(?P<dst>[A-Z0-9\s]+?)(?:/|$)",
    re.IGNORECASE,
)


@dataclass
class CircularLoopEvidence:
    loop_id: str
    txn_ids: list[str]
    hop_path: list[str]
    elapsed_hours: float
    inflated_volume: Decimal
    min_amount: Decimal
    max_amount: Decimal
    currency: CurrencyCode


def _parse_iso(ts: str) -> datetime:
    cleaned = ts.replace("Z", "+00:00")
    return datetime.fromisoformat(cleaned)


def detect_circular_flows(
    *,
    company_name: str,
    resolved_txns: list[ResolvedTransaction],
    currency: CurrencyCode,
) -> tuple[list[CircularLoopEvidence], list[NetworkNodeSchema], list[NetworkEdgeSchema], set[str]]:
    """
    Bounded temporal DFS cycle detector over NetworkX MultiDiGraph.
    Never uses naive nx.simple_cycles.
    """
    settings = get_settings()
    min_materiality = (
        settings.CIRCULAR_MIN_MATERIALITY_INR
        if currency == "INR"
        else settings.CIRCULAR_MIN_MATERIALITY_USD
    )

    graph = nx.MultiDiGraph()
    edge_records: list[dict] = []

    # Canonicalize entity names across transactions (e.g., "Shree" -> "Shree Logistics", "Kaveri Impex" -> "Kaveri Impex LLP")
    canonical_pool: list[str] = [company_name]
    for r in resolved_txns:
        if r.resolved_entity not in canonical_pool:
            canonical_pool.append(r.resolved_entity)

    def match_canonical(name: str) -> str:
        norm = normalize_entity_text(name)
        if not norm:
            return name
        best_name = name
        best_score = 0.0
        for cand in canonical_pool:
            cnorm = normalize_entity_text(cand)
            if not cnorm:
                continue
            score = fuzz.token_set_ratio(norm, cnorm)
            if score >= 82 and score > best_score:
                best_score = score
                best_name = cand
        return best_name

    for r in resolved_txns:
        txn = r.txn
        ts_dt = _parse_iso(txn.timestamp)
        amt = txn.debit if txn.debit > 0 else txn.credit
        if amt <= Decimal("0.00"):
            continue

        dst_resolved = match_canonical(r.resolved_entity)

        # Check if narration carries an observed intermediary leg (e.g. "SHREE TO KAVERI IMPEX")
        m_inter = INTERMEDIARY_HINT_RE.search(txn.raw_narration)
        if m_inter and txn.debit > 0:
            src_entity = match_canonical(m_inter.group("src").strip().title())
            dst_entity = dst_resolved
        elif txn.debit > 0:
            src_entity = company_name
            dst_entity = dst_resolved
        else:
            src_entity = dst_resolved
            dst_entity = company_name

        classification = "internal" if r.is_internal_transfer else "normal"
        graph.add_edge(
            src_entity,
            dst_entity,
            txn_id=txn.txn_id,
            timestamp=txn.timestamp,
            ts_dt=ts_dt,
            amount=amt,
            classification=classification,
        )
        edge_records.append(
            {
                "txn_id": txn.txn_id,
                "source": src_entity,
                "target": dst_entity,
                "amount": amt,
                "timestamp": txn.timestamp,
                "ts_dt": ts_dt,
                "classification": classification,
            }
        )

    # Bounded temporal DFS starting from edges originating at company_name
    loops: list[CircularLoopEvidence] = []
    seen_txn_sets: set[tuple[str, ...]] = set()
    circular_txn_ids: set[str] = set()

    max_window_seconds = settings.CIRCULAR_MAX_WINDOW_HOURS * 3600

    def dfs(
        start_node: str,
        curr_node: str,
        path_nodes: list[str],
        path_edges: list[dict],
        first_ts: datetime,
        prev_ts: datetime,
        prev_amt: Decimal,
    ) -> None:
        if len(path_edges) >= settings.CIRCULAR_MAX_HOPS:
            return

        if curr_node not in graph:
            return

        for _, next_node, _, data in graph.out_edges(curr_node, keys=True, data=True):
            if data["classification"] == "internal":
                continue
            if data["txn_id"] in {e["txn_id"] for e in path_edges}:
                continue

            amt: Decimal = data["amount"]
            if amt < min_materiality:
                continue

            ts_dt: datetime = data["ts_dt"]
            delta_prev = (ts_dt - prev_ts).total_seconds()
            delta_total = (ts_dt - first_ts).total_seconds()

            if delta_prev <= 0 or delta_total > max_window_seconds:
                continue

            min_allowed = prev_amt * settings.CIRCULAR_MIN_AMOUNT_RATIO
            max_allowed = prev_amt * settings.CIRCULAR_MAX_AMOUNT_RATIO
            if not (min_allowed <= amt <= max_allowed):
                continue

            next_edge = {
                "txn_id": data["txn_id"],
                "source": curr_node,
                "target": next_node,
                "amount": amt,
                "ts_dt": ts_dt,
            }
            next_edges = [*path_edges, next_edge]
            next_nodes = [*path_nodes, next_node]

            if next_node == start_node and len(next_edges) >= settings.CIRCULAR_MIN_HOPS:
                key = tuple(sorted(e["txn_id"] for e in next_edges))
                if key not in seen_txn_sets:
                    seen_txn_sets.add(key)
                    amounts = [e["amount"] for e in next_edges]
                    inflated = sum(amounts, Decimal("0.00")).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    elapsed_h = round(delta_total / 3600.0, 2)
                    loops.append(
                        CircularLoopEvidence(
                            loop_id=f"LOOP-{len(loops) + 1:02d}",
                            txn_ids=[e["txn_id"] for e in next_edges],
                            hop_path=next_nodes,
                            elapsed_hours=elapsed_h,
                            inflated_volume=inflated,
                            min_amount=min(amounts),
                            max_amount=max(amounts),
                            currency=currency,
                        )
                    )
                    circular_txn_ids.update(e["txn_id"] for e in next_edges)
            elif next_node not in path_nodes:
                dfs(start_node, next_node, next_nodes, next_edges, first_ts, ts_dt, amt)

    if company_name in graph:
        for _, next_node, _, data in graph.out_edges(company_name, keys=True, data=True):
            if data["classification"] == "internal":
                continue
            amt: Decimal = data["amount"]
            if amt < min_materiality:
                continue
            start_edge = {
                "txn_id": data["txn_id"],
                "source": company_name,
                "target": next_node,
                "amount": amt,
                "ts_dt": data["ts_dt"],
            }
            dfs(
                company_name,
                next_node,
                [company_name, next_node],
                [start_edge],
                data["ts_dt"],
                data["ts_dt"],
                amt,
            )

    # Build @xyflow/react nodes & edges
    nodes_schema, edges_schema = _build_xyflow_payload(
        company_name=company_name,
        edge_records=edge_records,
        circular_txn_ids=circular_txn_ids,
        currency=currency,
    )
    return loops, nodes_schema, edges_schema, circular_txn_ids


def _build_xyflow_payload(
    *,
    company_name: str,
    edge_records: list[dict],
    circular_txn_ids: set[str],
    currency: CurrencyCode,
) -> tuple[list[NetworkNodeSchema], list[NetworkEdgeSchema]]:
    inflows: dict[str, Decimal] = {}
    outflows: dict[str, Decimal] = {}
    entities: list[str] = [company_name]

    for e in edge_records:
        for ent in (e["source"], e["target"]):
            if ent not in entities:
                entities.append(ent)
        outflows[e["source"]] = outflows.get(e["source"], Decimal("0.00")) + e["amount"]
        inflows[e["target"]] = inflows.get(e["target"], Decimal("0.00")) + e["amount"]

    circular_entities: set[str] = set()
    for e in edge_records:
        if e["txn_id"] in circular_txn_ids:
            circular_entities.add(e["source"])
            circular_entities.add(e["target"])

    # Deterministic layout: subject on left/center, others arranged cleanly
    node_id_map: dict[str, str] = {}
    nodes: list[NetworkNodeSchema] = []
    other_idx = 0
    for ent in entities:
        nid = f"node-{re.sub(r'[^a-z0-9]+', '-', ent.lower()).strip('-')}"
        node_id_map[ent] = nid
        if ent == company_name:
            pos = PositionSchema(x=80, y=160)
            role = "Subject"
        else:
            col = 1 if other_idx < 2 else 2
            row = other_idx % 2
            pos = PositionSchema(x=380 if col == 1 else 680, y=60 + row * 200)
            other_idx += 1
            if "logistics" in ent.lower():
                role = "Logistics"
            elif "stripe" in ent.lower() or "internal" in ent.lower() or "od" in ent.lower():
                role = "Settlement"
            elif ent in circular_entities:
                role = "Shell Suspect"
            else:
                role = "Counterparty"

        risk_tag = (
            "Circular"
            if ent in circular_entities
            else ("Review" if "internal" in ent.lower() else "Normal")
        )
        nodes.append(
            NetworkNodeSchema(
                id=nid,
                label=ent,
                role=role,
                inflow=float(inflows.get(ent, Decimal("0.00"))),
                outflow=float(outflows.get(ent, Decimal("0.00"))),
                risk_tag=risk_tag,
                position=pos,
            )
        )

    edges: list[NetworkEdgeSchema] = []
    for idx, e in enumerate(edge_records, start=1):
        cls = e["classification"]
        if e["txn_id"] in circular_txn_ids:
            cls = "circular"
        edges.append(
            NetworkEdgeSchema(
                id=f"edge-{idx}",
                source=node_id_map[e["source"]],
                target=node_id_map[e["target"]],
                transaction_id=e["txn_id"],
                amount=float(e["amount"]),
                currency=currency,
                timestamp=e["timestamp"],
                classification=cls,
            )
        )

    return nodes, edges
