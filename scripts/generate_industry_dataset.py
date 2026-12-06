"""Deterministic large-scale enterprise industry ticket dataset generator.

Generates realistic multi-project TicketTree records (Payments, Auth, Billing,
Infra, Data, Security) plus a labeled evaluation question set.
"""

import argparse
import json
import random
from datetime import UTC, datetime, timedelta
from pathlib import Path

from tiketrag.schemas import (
    ACLScope,
    EdgeType,
    Priority,
    ReproductionStep,
    TicketComment,
    TicketDescription,
    TicketEdge,
    TicketFields,
    TicketTree,
)

_PROJECT_DOMAINS: list[dict[str, object]] = [
    {
        "project_id": "PAYMENTS",
        "groups": ["payments-eng", "support-l2"],
        "visibility": "internal",
        "impact_areas": ["Checkout", "3DS-Gateway", "Settlement", "Refunds"],
        "root_causes": [
            "Gateway connection pool exhaustion",
            "Idempotency key collision on retry",
            "TLS handshake timeout to acquirer",
            "Currency rounding mismatch in ledger",
        ],
        "titles": [
            "Checkout 504 timeout during 3DS challenge",
            "Duplicate capture on delayed webhook retry",
            "Refund settlement stuck in pending state",
            "Card tokenization latency spike in eu-west-1",
        ],
    },
    {
        "project_id": "AUTH",
        "groups": ["auth-eng", "platform-eng", "support-l2"],
        "visibility": "internal",
        "impact_areas": ["OAuth2", "SSO-SAML", "SessionStore", "MFA"],
        "root_causes": [
            "JWT refresh token race condition",
            "Redis session eviction under burst load",
            "Clock skew on SAML assertion validation",
            "Rate limiter misconfiguration on /oauth/token",
        ],
        "titles": [
            "Concurrent API calls trigger 401 on token refresh",
            "SAML SSO login fails for Okta enterprise tenants",
            "MFA TOTP verification rejects valid codes near minute boundary",
            "Session cookie dropped behind regional proxy",
        ],
    },
    {
        "project_id": "BILLING",
        "groups": ["billing-eng", "support-l2"],
        "visibility": "internal",
        "impact_areas": ["Invoicing", "UsageMetering", "Subscriptions", "Tax"],
        "root_causes": [
            "Missing UTF-8 font fallback in PDF renderer",
            "Out-of-order Kafka metering event",
            "Proration rounding drift on mid-cycle upgrade",
            "Tax jurisdiction lookup timeout",
        ],
        "titles": [
            "Invoice PDF export fails for non-ASCII customer names",
            "Usage metering double-counts burst events after rebalance",
            "Mid-cycle plan upgrade generates incorrect proration line",
            "VAT calculation fallback returns 0% on timeout",
        ],
    },
    {
        "project_id": "INFRA",
        "groups": ["sre-oncall", "platform-eng"],
        "visibility": "internal",
        "impact_areas": ["Kubernetes", "PostgreSQL", "Kafka", "Observability"],
        "root_causes": [
            "Pod OOMKilled due to unbounded cache growth",
            "PostgreSQL deadlock on concurrent batch upsert",
            "Kafka consumer group rebalance storm",
            "CoreDNS UDP conntrack table exhaustion",
        ],
        "titles": [
            "Worker pods OOMKilled during nightly backfill",
            "PostgreSQL lock contention on outbox polling",
            "Kafka consumer lag exceeds SLA threshold in prod",
            "Intermittent DNS resolution failures across cluster",
        ],
    },
    {
        "project_id": "SECURITY",
        "groups": ["security-ops"],
        "visibility": "restricted",
        "impact_areas": ["IAM", "KMS", "AuditLog", "Secrets"],
        "root_causes": [
            "Expired KMS signing key in staging",
            "Over-permissive service role policy",
            "Unredacted header in debug trace",
            "Stale certificate pinned in webhook client",
        ],
        "titles": [
            "Restricted KMS key rotation incident",
            "Audit of service account least-privilege scope",
            "PII redaction rule gap in edge access logs",
            "Webhook mTLS certificate expiry warning",
        ],
    },
]

_STATUSES = ["Open", "In Progress", "Mitigated", "Resolved", "Closed"]
_PRIORITIES = [Priority.CRITICAL, Priority.HIGH, Priority.MEDIUM, Priority.LOW]
_AUTHORS = ["eng-alice", "eng-bob", "sre-carol", "sec-dave", "support-eve"]


def generate_dataset(count: int = 2500, seed: int = 42) -> list[TicketTree]:
    """Generate `count` deterministic, interconnected enterprise TicketTree records."""
    rng = random.Random(seed)
    base_time = datetime(2026, 1, 1, 9, 0, tzinfo=UTC)
    tickets: list[TicketTree] = []

    for i in range(1, count + 1):
        domain = _PROJECT_DOMAINS[(i - 1) % len(_PROJECT_DOMAINS)]
        project_id = str(domain["project_id"])
        ticket_id = f"{project_id[:3]}-{1000 + i}"
        priority = rng.choice(_PRIORITIES)
        status = rng.choice(_STATUSES)
        impact_areas: list[str] = domain["impact_areas"]  # type: ignore[assignment]
        root_causes: list[str] = domain["root_causes"]  # type: ignore[assignment]
        titles: list[str] = domain["titles"]  # type: ignore[assignment]
        groups: list[str] = domain["groups"]  # type: ignore[assignment]

        impact_area = rng.choice(impact_areas)
        root_cause = rng.choice(root_causes)
        title = f"{rng.choice(titles)} (#{i})"
        created = base_time + timedelta(hours=i)

        comments = [
            TicketComment(
                comment_id=f"C-{ticket_id}-{c_idx}",
                author_id=rng.choice(_AUTHORS),
                created_at=created + timedelta(hours=c_idx + 1),
                body=(
                    f"Investigation note {c_idx + 1} for {ticket_id}: "
                    f"observed {root_cause.lower()} in {impact_area} under load."
                ),
                visibility=str(domain["visibility"]),
            )
            for c_idx in range(rng.randint(1, 3))
        ]

        repro_steps: list[ReproductionStep] = []
        if i % 5 != 0:
            repro_steps = [
                ReproductionStep(
                    step_number=1,
                    instruction=f"Configure {impact_area} service with production-like load.",
                    expected_outcome="Requests complete within 500ms.",
                ),
                ReproductionStep(
                    step_number=2,
                    instruction=f"Trigger condition associated with {root_cause.lower()}.",
                    expected_outcome="System degrades gracefully without data loss.",
                ),
            ]

        edges: list[TicketEdge] = []
        if i > 5:
            target_idx = rng.randint(1, i - 1)
            target_domain = _PROJECT_DOMAINS[(target_idx - 1) % len(_PROJECT_DOMAINS)]
            target_proj = str(target_domain["project_id"])
            target_id = f"{target_proj[:3]}-{1000 + target_idx}"
            edge_type = rng.choice([EdgeType.CLONE_FROM, EdgeType.BLOCKS, EdgeType.SIMILAR_TO])
            is_inferred = edge_type == EdgeType.SIMILAR_TO
            edges.append(
                TicketEdge(
                    edge_type=edge_type,
                    target_ticket_id=target_id,
                    inferred=is_inferred,
                    confidence=round(rng.uniform(0.72, 0.96), 2) if is_inferred else None,
                )
            )

        tickets.append(
            TicketTree(
                ticket_id=ticket_id,
                tenant_id="acme",
                project_id=project_id,
                source_version=f"v{rng.randint(1, 4)}",
                title=title,
                description=TicketDescription(
                    node_id=f"{ticket_id}#desc",
                    text=(
                        f"Enterprise incident in {project_id}/{impact_area}. "
                        f"Root cause identified as: {root_cause}. Priority: {priority.value}."
                    ),
                ),
                fields=TicketFields(
                    priority=priority,
                    status=status,
                    root_cause=root_cause,
                    impact_area=impact_area,
                    extra={"env": "prod", "region": rng.choice(["us-east-1", "eu-west-1"])},
                ),
                comments=comments,
                reproduction_steps=repro_steps,
                edges=edges,
                acl=ACLScope(
                    tenant_id="acme",
                    project_id=project_id,
                    allowed_groups=groups,
                    visibility=str(domain["visibility"]),
                ),
            )
        )
    return tickets


def build_eval_questions(
    tickets: list[TicketTree], sample_size: int = 50
) -> list[dict[str, object]]:
    """Build a labeled evaluation benchmark set from generated tickets."""
    eval_items: list[dict[str, object]] = []
    step = max(1, len(tickets) // sample_size)
    for t in tickets[::step][:sample_size]:
        eval_items.append(
            {
                "question": f"What is the root cause and reproduction steps for {t.ticket_id}?",
                "expected_ticket_id": t.ticket_id,
                "allowed_groups": t.acl.allowed_groups,
                "expect_abstain_for_unauthorized": t.project_id == "SECURITY",
            }
        )
    return eval_items


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate large-scale industry ticket dataset.")
    parser.add_argument("--count", type=int, default=2500, help="Number of tickets to generate")
    parser.add_argument("--seed", type=int, default=42, help="Random seed")
    parser.add_argument("--out-dir", type=Path, default=Path("data"), help="Output directory")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    tickets = generate_dataset(count=args.count, seed=args.seed)
    eval_questions = build_eval_questions(tickets)

    tickets_path = args.out_dir / f"industry_tickets_{args.count}.json"
    eval_path = args.out_dir / "industry_eval_questions.json"

    tickets_path.write_text(
        json.dumps([t.model_dump(mode="json") for t in tickets], indent=2),
        encoding="utf-8",
    )
    eval_path.write_text(json.dumps(eval_questions, indent=2), encoding="utf-8")
    print(f"Generated {len(tickets)} tickets -> {tickets_path}")
    print(f"Generated {len(eval_questions)} eval questions -> {eval_path}")


if __name__ == "__main__":
    main()
