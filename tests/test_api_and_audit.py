"""Tests for FastAPI REST API and privacy-conscious AuditLogger (PRD FR-11, FR-12, X-07)."""

from pathlib import Path

from fastapi.testclient import TestClient

from tiketrag.api.app import _safe_eval_expr, create_app
from tiketrag.ingestion.connectors import FixtureConnector

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def test_api_end_to_end_ingest_query_feedback_and_audit() -> None:
    app = create_app()
    client = TestClient(app)

    health = client.get("/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    tickets = [
        t.model_dump(mode="json")
        for t in FixtureConnector(FIXTURES_DIR / "sample_tickets.json").fetch_tickets()
    ]
    ingest_resp = client.post("/ingest/tickets", json={"tickets": tickets})
    assert ingest_resp.status_code == 200
    assert ingest_resp.json()["processed"] == 3

    # Missing groups -> 403 Forbidden
    unauth_resp = client.post(
        "/query",
        json={
            "question": "What happened in TKT-101?",
            "user_id": "u1",
            "tenant_id": "acme",
            "groups": [],
        },
    )
    assert unauth_resp.status_code == 403

    # Authorized query
    query_resp = client.post(
        "/query",
        json={
            "question": "What are the reproduction steps for TKT-101?",
            "user_id": "u1",
            "tenant_id": "acme",
            "groups": ["payments-eng"],
        },
    )
    assert query_resp.status_code == 200
    data = query_resp.json()
    assert data["abstained"] is False
    assert any(c["ticket_id"] == "TKT-101" for c in data["citations"])

    # Audit log must exist and must NOT contain raw question or ticket body text
    audit_resp = client.get("/audit")
    assert audit_resp.status_code == 200
    records = audit_resp.json()
    assert len(records) == 1
    assert "raw_question" not in records[0]
    assert records[0]["user_id"] == "u1"
    assert records[0]["abstained"] is False

    # Feedback endpoint
    fb_resp = client.post(
        "/feedback",
        json={"query_id": records[0]["query_id"], "helpful": True, "reason": "Accurate steps"},
    )
    assert fb_resp.status_code == 200
    assert fb_resp.json()["recorded"] is True

    chat_page = client.get("/chat")
    assert chat_page.status_code == 200
    assert "qwen3-4b-uncensored-q4" in chat_page.text
    assert "tok/s" in chat_page.text
    assert "errlog" in chat_page.text
    assert 'id="tools"' in chat_page.text
    assert _safe_eval_expr("40 + 2 * 3") == "46.0"
