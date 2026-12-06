"""Tests for FixtureConnector and PlaneConnector (PRD I-01, I-02, G-01, G-02)."""

from pathlib import Path

import httpx
import pytest

from tiketrag.ingestion.connectors import FixtureConnector, IngestionError, PlaneConnector
from tiketrag.schemas import EdgeType, Priority

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_fixture_connector_loads_json_and_csv() -> None:
    json_conn = FixtureConnector(FIXTURES_DIR / "sample_tickets.json")
    json_tickets = json_conn.fetch_tickets()
    assert len(json_tickets) == 3
    assert json_tickets[0].ticket_id == "TKT-101"
    assert len(json_tickets[0].reproduction_steps) == 2

    csv_conn = FixtureConnector(FIXTURES_DIR / "sample_tickets.csv")
    csv_tickets = csv_conn.fetch_tickets()
    assert len(csv_tickets) == 2
    assert csv_tickets[0].ticket_id == "TKT-201"
    assert csv_tickets[0].acl.allowed_groups == ["billing-eng", "support-l2"]


def test_fixture_connector_rejects_malformed_record(tmp_path: Path) -> None:
    bad_file = tmp_path / "bad.json"
    bad_file.write_text('[{"ticket_id": ""}]', encoding="utf-8")

    conn = FixtureConnector(bad_file)
    with pytest.raises(IngestionError):
        conn.fetch_tickets()


def test_plane_connector_normalizes_issues_links_and_comments() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/issues/"):
            return httpx.Response(
                200,
                json={
                    "next_page_results": False,
                    "results": [
                        {
                            "id": "issue-uuid-1",
                            "sequence_id": 42,
                            "name": "Auth token refresh race condition",
                            "description_stripped": "Concurrent requests trigger 401.",
                            "priority": "high",
                            "state_detail": {"name": "In Progress"},
                            "labels": ["root_cause:token_race", "impact:auth"],
                            "updated_at": "2026-12-06T10:00:00Z",
                            "comments": [
                                {
                                    "id": "c-1",
                                    "actor_detail": {"id": "dev-1"},
                                    "created_at": "2026-12-06T11:00:00Z",
                                    "comment_stripped": "Observed under 20 RPS.",
                                    "access": "INTERNAL",
                                }
                            ],
                            "links": [
                                {
                                    "relation": "blocked_by",
                                    "related_issue_identifier": "AUTH-12",
                                }
                            ],
                        }
                    ],
                },
            )
        return httpx.Response(404)

    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url="https://plane.example.com")

    connector = PlaneConnector(
        base_url="https://plane.example.com",
        api_key="test-token",
        workspace_slug="acme",
        project_id="proj-auth",
        project_key="AUTH",
        allowed_groups=["auth-eng"],
        client=client,
    )
    tickets = connector.fetch_tickets()

    assert len(tickets) == 1
    t = tickets[0]
    assert t.ticket_id == "AUTH-42"
    assert t.fields.priority == Priority.HIGH
    assert t.fields.status == "In Progress"
    assert t.fields.root_cause == "token_race"
    assert t.fields.impact_area == "auth"
    assert len(t.comments) == 1
    assert t.edges[0].edge_type == EdgeType.CLONE_FROM or t.edges[0].edge_type == EdgeType.BLOCKS
    assert t.edges[0].target_ticket_id == "AUTH-12"
    assert t.acl.allowed_groups == ["auth-eng"]
