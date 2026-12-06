"""Graph store writers (InMemory for tests/offline and scalable Neo4j UNWIND/indexed writer)."""

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Protocol

from neo4j import Driver, GraphDatabase

from tiketrag.schemas import ACLContext, EdgeType, TicketTree


@dataclass
class GraphNeighbor:
    """Authorized neighbor ticket discovered via graph traversal."""

    ticket_id: str
    title: str
    edge_type: EdgeType
    depth: int
    inferred: bool


class GraphStore(Protocol):
    """Protocol for ticket knowledge graph persistence and bounded traversal."""

    def upsert_ticket_tree(self, ticket: TicketTree) -> None: ...
    def upsert_ticket_trees_batch(
        self, tickets: list[TicketTree], chunk_size: int = 100
    ) -> None: ...
    def delete_ticket_tree(self, ticket_id: str) -> None: ...
    def get_neighbors(
        self, ticket_id: str, acl: ACLContext, max_depth: int = 2, limit: int = 50
    ) -> list[GraphNeighbor]: ...
    def get_indexed_versions(self) -> dict[str, str]: ...


class InMemoryGraphStore:
    """In-memory graph store enforcing ACLs and bounded-depth/limit traversal."""

    def __init__(self) -> None:
        self._tickets: dict[str, TicketTree] = {}

    def upsert_ticket_tree(self, ticket: TicketTree) -> None:
        self._tickets[ticket.ticket_id] = ticket

    def upsert_ticket_trees_batch(self, tickets: list[TicketTree], chunk_size: int = 100) -> None:
        for ticket in tickets:
            self._tickets[ticket.ticket_id] = ticket

    def delete_ticket_tree(self, ticket_id: str) -> None:
        self._tickets.pop(ticket_id, None)

    def get_indexed_versions(self) -> dict[str, str]:
        return {tid: t.source_version for tid, t in self._tickets.items()}

    def get_neighbors(
        self, ticket_id: str, acl: ACLContext, max_depth: int = 2, limit: int = 50
    ) -> list[GraphNeighbor]:
        start = self._tickets.get(ticket_id)
        if start is None or not _is_authorized(start, acl):
            return []

        visited = {ticket_id}
        queue: list[tuple[TicketTree, int]] = [(start, 0)]
        results: list[GraphNeighbor] = []

        while queue and len(results) < limit:
            current, depth = queue.pop(0)
            if depth >= max_depth:
                continue
            for edge in current.edges:
                if len(results) >= limit:
                    break
                target = self._tickets.get(edge.target_ticket_id)
                if target is None or target.ticket_id in visited:
                    continue
                if not _is_authorized(target, acl):
                    continue
                visited.add(target.ticket_id)
                results.append(
                    GraphNeighbor(
                        ticket_id=target.ticket_id,
                        title=target.title,
                        edge_type=edge.edge_type,
                        depth=depth + 1,
                        inferred=edge.inferred,
                    )
                )
                queue.append((target, depth + 1))

        return results


def _is_authorized(ticket: TicketTree, acl: ACLContext) -> bool:
    if ticket.deleted or ticket.acl.tenant_id != acl.tenant_id:
        return False
    return bool(set(ticket.acl.allowed_groups) & set(acl.groups))


_ALLOWED_EDGE_TYPES = {e.value for e in EdgeType}

_SCHEMA_STATEMENTS: tuple[str, ...] = (
    "CREATE CONSTRAINT ticket_id_unique IF NOT EXISTS FOR (t:Ticket) REQUIRE t.ticket_id IS UNIQUE",
    "CREATE CONSTRAINT desc_id_unique IF NOT EXISTS "
    "FOR (d:Description) REQUIRE d.node_id IS UNIQUE",
    "CREATE CONSTRAINT comment_id_unique IF NOT EXISTS "
    "FOR (c:Comment) REQUIRE c.comment_id IS UNIQUE",
    "CREATE CONSTRAINT repro_id_unique IF NOT EXISTS "
    "FOR (r:ReproductionStep) REQUIRE r.node_id IS UNIQUE",
    "CREATE INDEX ticket_tenant_project_idx IF NOT EXISTS "
    "FOR (t:Ticket) ON (t.tenant_id, t.project_id)",
    "CREATE INDEX ticket_priority_idx IF NOT EXISTS FOR (t:Ticket) ON (t.priority)",
    "CREATE INDEX ticket_root_cause_idx IF NOT EXISTS FOR (t:Ticket) ON (t.root_cause)",
)


class Neo4jGraphWriter:
    """Scalable Neo4j graph store using constraints, indexes, UNWIND batches, and pooling."""

    def __init__(
        self,
        uri: str,
        user: str,
        password: str,
        max_connection_pool_size: int = 50,
        connection_acquisition_timeout: float = 30.0,
    ) -> None:
        self._driver: Driver = GraphDatabase.driver(
            uri,
            auth=(user, password),
            max_connection_pool_size=max_connection_pool_size,
            connection_acquisition_timeout=connection_acquisition_timeout,
        )

    def close(self) -> None:
        self._driver.close()

    def ensure_schema(self) -> None:
        """Create unique constraints and composite indexes idempotently."""
        with self._driver.session() as session:
            for stmt in _SCHEMA_STATEMENTS:
                session.run(stmt)

    def upsert_ticket_tree(self, ticket: TicketTree) -> None:
        self.upsert_ticket_trees_batch([ticket], chunk_size=1)

    def upsert_ticket_trees_batch(self, tickets: list[TicketTree], chunk_size: int = 100) -> None:
        """Batch-upsert ticket trees using parameterized Cypher UNWIND."""
        if not tickets:
            return
        for idx in range(0, len(tickets), chunk_size):
            chunk = tickets[idx : idx + chunk_size]
            with self._driver.session() as session:
                session.execute_write(self._write_batch_tx, chunk)

    @staticmethod
    def _write_batch_tx(tx: Any, tickets: list[TicketTree]) -> None:
        ticket_rows = [
            {
                "ticket_id": t.ticket_id,
                "tenant_id": t.tenant_id,
                "project_id": t.project_id,
                "source_version": t.source_version,
                "title": t.title,
                "allowed_groups": t.acl.allowed_groups,
                "priority": t.fields.priority.value if t.fields.priority else None,
                "status": t.fields.status,
                "root_cause": t.fields.root_cause,
                "impact_area": t.fields.impact_area,
            }
            for t in tickets
        ]
        tx.run(
            """
            UNWIND $rows AS row
            MERGE (t:Ticket {ticket_id: row.ticket_id})
            SET t.tenant_id = row.tenant_id,
                t.project_id = row.project_id,
                t.source_version = row.source_version,
                t.title = row.title,
                t.allowed_groups = row.allowed_groups,
                t.priority = row.priority,
                t.status = row.status,
                t.root_cause = row.root_cause,
                t.impact_area = row.impact_area
            """,
            rows=ticket_rows,
        )

        desc_rows = [
            {
                "ticket_id": t.ticket_id,
                "node_id": t.description.node_id,
                "text": t.description.text,
            }
            for t in tickets
            if t.description is not None
        ]
        if desc_rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (t:Ticket {ticket_id: row.ticket_id})
                MERGE (d:Description {node_id: row.node_id})
                SET d.text = row.text
                MERGE (t)-[:HAS_DESCRIPTION]->(d)
                """,
                rows=desc_rows,
            )

        comment_rows = [
            {
                "ticket_id": t.ticket_id,
                "comment_id": c.comment_id,
                "author_id": c.author_id,
                "created_at": c.created_at.isoformat(),
                "body": c.body,
                "visibility": c.visibility,
            }
            for t in tickets
            for c in t.comments
        ]
        if comment_rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (t:Ticket {ticket_id: row.ticket_id})
                MERGE (c:Comment {comment_id: row.comment_id})
                SET c.author_id = row.author_id,
                    c.created_at = row.created_at,
                    c.body = row.body,
                    c.visibility = row.visibility
                MERGE (t)-[:HAS_COMMENTS]->(c)
                """,
                rows=comment_rows,
            )

        repro_rows = [
            {
                "ticket_id": t.ticket_id,
                "node_id": f"{t.ticket_id}#repro#{s.step_number}",
                "step_number": s.step_number,
                "instruction": s.instruction,
                "expected_outcome": s.expected_outcome,
            }
            for t in tickets
            for s in t.reproduction_steps
        ]
        if repro_rows:
            tx.run(
                """
                UNWIND $rows AS row
                MATCH (t:Ticket {ticket_id: row.ticket_id})
                MERGE (r:ReproductionStep {node_id: row.node_id})
                SET r.step_number = row.step_number,
                    r.instruction = row.instruction,
                    r.expected_outcome = row.expected_outcome
                MERGE (t)-[:HAS_STEPS_TO_REPRODUCE]->(r)
                """,
                rows=repro_rows,
            )

        edges_by_type: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for t in tickets:
            for e in t.edges:
                if e.edge_type.value in _ALLOWED_EDGE_TYPES:
                    edges_by_type[e.edge_type.value].append(
                        {
                            "src_id": t.ticket_id,
                            "dst_id": e.target_ticket_id,
                            "inferred": e.inferred,
                            "confidence": e.confidence,
                        }
                    )
        for edge_type, edge_rows in edges_by_type.items():
            cypher = (
                "UNWIND $rows AS row "
                "MATCH (src:Ticket {ticket_id: row.src_id}) "
                "MERGE (dst:Ticket {ticket_id: row.dst_id}) "
                f"MERGE (src)-[r:{edge_type}]->(dst) "
                "SET r.inferred = row.inferred, r.confidence = row.confidence"
            )
            tx.run(cypher, rows=edge_rows)

    def delete_ticket_tree(self, ticket_id: str) -> None:
        with self._driver.session() as session:
            session.run(
                """
                MATCH (t:Ticket {ticket_id: $ticket_id})
                OPTIONAL MATCH (t)-[:HAS_DESCRIPTION|HAS_COMMENTS|HAS_STEPS_TO_REPRODUCE]->(child)
                DETACH DELETE child, t
                """,
                ticket_id=ticket_id,
            )

    def get_neighbors(
        self, ticket_id: str, acl: ACLContext, max_depth: int = 2, limit: int = 50
    ) -> list[GraphNeighbor]:
        bounded_depth = max(1, min(max_depth, 3))
        bounded_limit = max(1, min(limit, 200))
        cypher = f"""
        MATCH (src:Ticket {{ticket_id: $ticket_id, tenant_id: $tenant_id}})
        WHERE any(g IN src.allowed_groups WHERE g IN $groups)
        MATCH p = (src)-[
            r:CLONE_FROM|CLONE_TO|BLOCKS|DUPLICATES|SIMILAR_TO*1..{bounded_depth}
        ]->(dst:Ticket)
        WHERE dst.tenant_id = $tenant_id
          AND any(g IN dst.allowed_groups WHERE g IN $groups)
        WITH dst, relationships(p) AS rels, length(p) AS depth
        RETURN DISTINCT dst.ticket_id AS ticket_id,
               coalesce(dst.title, dst.ticket_id) AS title,
               type(rels[-1]) AS edge_type,
               depth,
               coalesce(rels[-1].inferred, false) AS inferred
        LIMIT $limit
        """
        with self._driver.session() as session:
            rows = session.run(
                cypher,
                ticket_id=ticket_id,
                tenant_id=acl.tenant_id,
                groups=acl.groups,
                limit=bounded_limit,
            )
            return [
                GraphNeighbor(
                    ticket_id=row["ticket_id"],
                    title=row["title"],
                    edge_type=EdgeType(row["edge_type"]),
                    depth=int(row["depth"]),
                    inferred=bool(row["inferred"]),
                )
                for row in rows
            ]

    def get_indexed_versions(self) -> dict[str, str]:
        with self._driver.session() as session:
            rows = session.run(
                "MATCH (t:Ticket) WHERE t.source_version IS NOT NULL "
                "RETURN t.ticket_id AS ticket_id, t.source_version AS source_version"
            )
            return {row["ticket_id"]: row["source_version"] for row in rows}
