"""Graph store writers (InMemory for tests/offline and Neo4j parameterized Cypher)."""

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
    def delete_ticket_tree(self, ticket_id: str) -> None: ...
    def get_neighbors(
        self, ticket_id: str, acl: ACLContext, max_depth: int = 2
    ) -> list[GraphNeighbor]: ...
    def get_indexed_versions(self) -> dict[str, str]: ...


class InMemoryGraphStore:
    """In-memory graph store enforcing ACLs and bounded-depth traversal."""

    def __init__(self) -> None:
        self._tickets: dict[str, TicketTree] = {}

    def upsert_ticket_tree(self, ticket: TicketTree) -> None:
        self._tickets[ticket.ticket_id] = ticket

    def delete_ticket_tree(self, ticket_id: str) -> None:
        self._tickets.pop(ticket_id, None)

    def get_indexed_versions(self) -> dict[str, str]:
        return {tid: t.source_version for tid, t in self._tickets.items()}

    def get_neighbors(
        self, ticket_id: str, acl: ACLContext, max_depth: int = 2
    ) -> list[GraphNeighbor]:
        start = self._tickets.get(ticket_id)
        if start is None or not _is_authorized(start, acl):
            return []

        visited = {ticket_id}
        queue: list[tuple[TicketTree, int]] = [(start, 0)]
        results: list[GraphNeighbor] = []

        while queue:
            current, depth = queue.pop(0)
            if depth >= max_depth:
                continue
            for edge in current.edges:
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


class Neo4jGraphWriter:
    """Neo4j graph store using strictly parameterized Cypher queries."""

    def __init__(self, uri: str, user: str, password: str) -> None:
        self._driver: Driver = GraphDatabase.driver(uri, auth=(user, password))

    def close(self) -> None:
        self._driver.close()

    def upsert_ticket_tree(self, ticket: TicketTree) -> None:
        with self._driver.session() as session:
            session.execute_write(self._write_ticket_tx, ticket)

    @staticmethod
    def _write_ticket_tx(tx: Any, ticket: TicketTree) -> None:
        tx.run(
            """
            MERGE (t:Ticket {ticket_id: $ticket_id})
            SET t.tenant_id = $tenant_id,
                t.project_id = $project_id,
                t.source_version = $source_version,
                t.title = $title,
                t.allowed_groups = $allowed_groups,
                t.priority = $priority,
                t.status = $status,
                t.root_cause = $root_cause,
                t.impact_area = $impact_area
            """,
            ticket_id=ticket.ticket_id,
            tenant_id=ticket.tenant_id,
            project_id=ticket.project_id,
            source_version=ticket.source_version,
            title=ticket.title,
            allowed_groups=ticket.acl.allowed_groups,
            priority=ticket.fields.priority.value if ticket.fields.priority else None,
            status=ticket.fields.status,
            root_cause=ticket.fields.root_cause,
            impact_area=ticket.fields.impact_area,
        )
        if ticket.description is not None:
            tx.run(
                """
                MATCH (t:Ticket {ticket_id: $ticket_id})
                MERGE (d:Description {node_id: $node_id})
                SET d.text = $text
                MERGE (t)-[:HAS_DESCRIPTION]->(d)
                """,
                ticket_id=ticket.ticket_id,
                node_id=ticket.description.node_id,
                text=ticket.description.text,
            )
        for comment in ticket.comments:
            tx.run(
                """
                MATCH (t:Ticket {ticket_id: $ticket_id})
                MERGE (c:Comment {comment_id: $comment_id})
                SET c.author_id = $author_id,
                    c.created_at = $created_at,
                    c.body = $body,
                    c.visibility = $visibility
                MERGE (t)-[:HAS_COMMENTS]->(c)
                """,
                ticket_id=ticket.ticket_id,
                comment_id=comment.comment_id,
                author_id=comment.author_id,
                created_at=comment.created_at.isoformat(),
                body=comment.body,
                visibility=comment.visibility,
            )
        for edge in ticket.edges:
            if edge.edge_type.value not in _ALLOWED_EDGE_TYPES:
                continue
            cypher = (
                "MATCH (src:Ticket {ticket_id: $src_id}) "
                "MERGE (dst:Ticket {ticket_id: $dst_id}) "
                f"MERGE (src)-[r:{edge.edge_type.value}]->(dst) "
                "SET r.inferred = $inferred, r.confidence = $confidence"
            )
            tx.run(
                cypher,
                src_id=ticket.ticket_id,
                dst_id=edge.target_ticket_id,
                inferred=edge.inferred,
                confidence=edge.confidence,
            )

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
        self, ticket_id: str, acl: ACLContext, max_depth: int = 2
    ) -> list[GraphNeighbor]:
        bounded_depth = max(1, min(max_depth, 3))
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
        """
        with self._driver.session() as session:
            rows = session.run(
                cypher,
                ticket_id=ticket_id,
                tenant_id=acl.tenant_id,
                groups=acl.groups,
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
