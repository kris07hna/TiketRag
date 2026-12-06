"""Tests for scalable graph batching, hub traversal limits, and schema statements."""

from unittest.mock import MagicMock

from tiketrag.ingestion.graph_writer import (
    _SCHEMA_STATEMENTS,
    InMemoryGraphStore,
    Neo4jGraphWriter,
)
from tiketrag.schemas import (
    ACLContext,
    ACLScope,
    EdgeType,
    TicketEdge,
    TicketFields,
    TicketTree,
)


def _make_ticket(tid: str, targets: list[str] | None = None) -> TicketTree:
    return TicketTree(
        ticket_id=tid,
        tenant_id="acme",
        project_id="CORE",
        source_version="v1",
        title=f"Ticket {tid}",
        fields=TicketFields(status="Open"),
        edges=[
            TicketEdge(
                edge_type=EdgeType.SIMILAR_TO,
                target_ticket_id=t,
                inferred=True,
                confidence=0.8,
            )
            for t in (targets or [])
        ],
        acl=ACLScope(tenant_id="acme", project_id="CORE", allowed_groups=["core-eng"]),
    )


def test_inmemory_graph_batch_upsert_and_neighbor_limit() -> None:
    store = InMemoryGraphStore()
    targets = [f"TKT-{i}" for i in range(2, 25)]
    tickets = [_make_ticket("TKT-1", targets=targets)] + [_make_ticket(t) for t in targets]

    store.upsert_ticket_trees_batch(tickets, chunk_size=5)
    assert len(store.get_indexed_versions()) == 24

    acl = ACLContext(user_id="u1", tenant_id="acme", groups=["core-eng"])
    neighbors = store.get_neighbors("TKT-1", acl=acl, max_depth=2, limit=5)
    assert len(neighbors) == 5


def test_neo4j_schema_statements_include_constraints_and_indexes() -> None:
    assert any("CREATE CONSTRAINT ticket_id_unique" in s for s in _SCHEMA_STATEMENTS)
    assert any("CREATE INDEX ticket_tenant_project_idx" in s for s in _SCHEMA_STATEMENTS)


def test_neo4j_batch_tx_uses_unwind() -> None:
    tx = MagicMock()
    tickets = [_make_ticket("TKT-1", targets=["TKT-2"]), _make_ticket("TKT-2")]
    Neo4jGraphWriter._write_batch_tx(tx, tickets)

    cypher_calls = [call.args[0] for call in tx.run.call_args_list]
    assert any("UNWIND $rows AS row" in c and "MERGE (t:Ticket" in c for c in cypher_calls)
    assert any("UNWIND $rows AS row" in c and "SIMILAR_TO" in c for c in cypher_calls)
