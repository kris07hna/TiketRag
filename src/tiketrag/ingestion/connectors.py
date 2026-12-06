"""Source ticket connectors (JSON/CSV fixtures and Plane open-source Jira-like API)."""

import csv
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
from pydantic import ValidationError

from tiketrag.schemas import (
    ACLScope,
    EdgeType,
    Priority,
    TicketComment,
    TicketDescription,
    TicketEdge,
    TicketFields,
    TicketTree,
)


class IngestionError(Exception):
    """Raised when a source payload cannot be fetched or validated."""


class TicketSourceConnector(Protocol):
    """Interface for all ticket source connectors."""

    def fetch_tickets(self) -> list[TicketTree]:
        """Fetch and normalize source tickets into canonical TicketTree records."""
        ...


class FixtureConnector:
    """Loads sanitized JSON or CSV ticket fixtures into canonical TicketTree objects."""

    def __init__(self, path: Path, tenant_id: str = "acme") -> None:
        self._path = path
        self._tenant_id = tenant_id

    def fetch_tickets(self) -> list[TicketTree]:
        if not self._path.exists():
            raise IngestionError(f"Fixture file not found: {self._path}")

        suffix = self._path.suffix.lower()
        if suffix == ".json":
            return self._load_json()
        if suffix == ".csv":
            return self._load_csv()
        raise IngestionError(f"Unsupported fixture format: {suffix}")

    def _load_json(self) -> list[TicketTree]:
        try:
            raw_data = json.loads(self._path.read_text(encoding="utf-8"))
            if not isinstance(raw_data, list):
                raise IngestionError("JSON fixture root must be a list of tickets.")
            return [TicketTree.model_validate(item) for item in raw_data]
        except (json.JSONDecodeError, ValidationError) as exc:
            raise IngestionError(f"Invalid JSON ticket fixture: {exc}") from exc

    def _load_csv(self) -> list[TicketTree]:
        tickets: list[TicketTree] = []
        try:
            with self._path.open(encoding="utf-8", newline="") as handle:
                reader = csv.DictReader(handle)
                for row in reader:
                    ticket_id = row["ticket_id"].strip()
                    tenant_id = row.get("tenant_id", self._tenant_id).strip() or self._tenant_id
                    project_id = row["project_id"].strip()
                    groups = [
                        g.strip() for g in row.get("allowed_groups", "").split("|") if g.strip()
                    ]
                    raw_priority = row.get("priority", "").strip().lower()
                    priority = Priority(raw_priority) if raw_priority else None
                    desc_text = row.get("description", "").strip()
                    tickets.append(
                        TicketTree(
                            ticket_id=ticket_id,
                            tenant_id=tenant_id,
                            project_id=project_id,
                            source_version=row.get("source_version", "v1").strip() or "v1",
                            title=row["title"].strip(),
                            description=(
                                TicketDescription(node_id=f"{ticket_id}#desc", text=desc_text)
                                if desc_text
                                else None
                            ),
                            fields=TicketFields(
                                priority=priority,
                                status=row.get("status", "Open").strip() or "Open",
                                root_cause=row.get("root_cause", "").strip() or None,
                                impact_area=row.get("impact_area", "").strip() or None,
                            ),
                            acl=ACLScope(
                                tenant_id=tenant_id,
                                project_id=project_id,
                                allowed_groups=groups or ["default"],
                            ),
                        )
                    )
        except (KeyError, ValueError, ValidationError) as exc:
            raise IngestionError(f"Invalid CSV ticket fixture: {exc}") from exc
        return tickets


_PLANE_EDGE_MAP: dict[str, EdgeType] = {
    "blocked_by": EdgeType.BLOCKS,
    "blocks": EdgeType.BLOCKS,
    "duplicate": EdgeType.DUPLICATES,
    "duplicates": EdgeType.DUPLICATES,
    "cloned_from": EdgeType.CLONE_FROM,
    "clone_from": EdgeType.CLONE_FROM,
    "cloned_to": EdgeType.CLONE_TO,
    "clone_to": EdgeType.CLONE_TO,
}


class PlaneConnector:
    """Connector for Plane (open-source Jira-like issue tracker) REST API v1."""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        workspace_slug: str,
        project_id: str,
        project_key: str = "TKT",
        tenant_id: str = "acme",
        allowed_groups: list[str] | None = None,
        client: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._workspace_slug = workspace_slug
        self._project_id = project_id
        self._project_key = project_key
        self._tenant_id = tenant_id
        self._allowed_groups = allowed_groups or [f"{project_key.lower()}-members"]
        self._client = client

    def fetch_tickets(self) -> list[TicketTree]:
        """Fetch paginated issues from Plane and normalize to TicketTree."""
        headers = {"X-API-Key": self._api_key, "Accept": "application/json"}
        url = (
            f"{self._base_url}/api/v1/workspaces/{self._workspace_slug}"
            f"/projects/{self._project_id}/issues/"
        )

        tickets: list[TicketTree] = []
        cursor: str | None = None
        owns_client = self._client is None
        client = self._client or httpx.Client(timeout=15.0)

        try:
            while True:
                params: dict[str, str] = {"per_page": "50"}
                if cursor:
                    params["cursor"] = cursor
                response = client.get(url, headers=headers, params=params)
                response.raise_for_status()
                payload = response.json()
                for raw_issue in payload.get("results", []):
                    tickets.append(self._normalize_issue(raw_issue))
                if not payload.get("next_page_results"):
                    break
                cursor = payload.get("next_cursor")
                if not cursor:
                    break
        except (httpx.HTTPError, KeyError, ValueError, ValidationError) as exc:
            raise IngestionError(f"Plane API ingestion failed: {exc}") from exc
        finally:
            if owns_client:
                client.close()

        return tickets

    def _normalize_issue(self, raw: dict[str, Any]) -> TicketTree:
        seq = raw.get("sequence_id")
        ticket_id = f"{self._project_key}-{seq}" if seq is not None else str(raw["id"])
        raw_prio = str(raw.get("priority") or "").lower()
        priority = Priority(raw_prio) if raw_prio in {p.value for p in Priority} else None

        labels = [str(lbl) for lbl in raw.get("labels", [])]
        root_cause = _extract_prefixed_label(labels, "root_cause:")
        impact_area = _extract_prefixed_label(labels, "impact:")

        state_detail = raw.get("state_detail") or {}
        status = str(state_detail.get("name") or raw.get("state") or "Open")
        desc_text = str(raw.get("description_stripped") or raw.get("description") or "").strip()

        comments: list[TicketComment] = []
        for c in raw.get("comments", []):
            actor = c.get("actor_detail") or {}
            created_raw = c.get("created_at") or datetime.now(UTC).isoformat()
            comments.append(
                TicketComment(
                    comment_id=str(c["id"]),
                    author_id=str(actor.get("id") or "unknown"),
                    created_at=datetime.fromisoformat(str(created_raw).replace("Z", "+00:00")),
                    body=str(c.get("comment_stripped") or c.get("comment") or ""),
                    visibility=str(c.get("access") or "internal").lower(),
                )
            )

        edges: list[TicketEdge] = []
        for link in raw.get("links", []):
            rel = str(link.get("relation") or "").lower()
            target = str(link.get("related_issue_identifier") or link.get("related_issue") or "")
            if rel in _PLANE_EDGE_MAP and target:
                edges.append(
                    TicketEdge(
                        edge_type=_PLANE_EDGE_MAP[rel],
                        target_ticket_id=target,
                        inferred=False,
                    )
                )

        return TicketTree(
            ticket_id=ticket_id,
            tenant_id=self._tenant_id,
            project_id=self._project_key,
            source_version=str(raw.get("updated_at") or "v1"),
            title=str(raw["name"]),
            description=(
                TicketDescription(node_id=f"{ticket_id}#desc", text=desc_text)
                if desc_text
                else None
            ),
            fields=TicketFields(
                priority=priority,
                status=status,
                root_cause=root_cause,
                impact_area=impact_area,
            ),
            comments=comments,
            edges=edges,
            acl=ACLScope(
                tenant_id=self._tenant_id,
                project_id=self._project_key,
                allowed_groups=self._allowed_groups,
            ),
        )


def _extract_prefixed_label(labels: list[str], prefix: str) -> str | None:
    for label in labels:
        if label.startswith(prefix):
            return label[len(prefix) :].strip() or None
    return None
