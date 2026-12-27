"""Synthetic ledger-to-review integration fixture (Workstream A4).

Demonstrates the combined workflow Four's adapter (Workstream B)
plugs into: a synthetic sample-repo review is created as one durable
work item, claimed, submitted with evidence, and decided by the owner
capability. No live services, repositories or data.
"""
from __future__ import annotations
from .ledger import Ledger, State

SYNTHETIC_EVIDENCE = "synthetic://sample-repo/review-report.md"


def run_synthetic_review(ledger: Ledger, *, worker: str = "four",
                         evidence_ref: str = SYNTHETIC_EVIDENCE,
                         idempotency_key: str = "synthetic-review-1"):
    item = ledger.create_item("Synthetic sample-repo review", actor="james",
                              idempotency_key=idempotency_key)
    if item.state is State.QUEUED:
        item = ledger.claim(item.id, actor=worker)
    if item.state is State.IN_PROGRESS:
        item = ledger.transition(item.id, State.NEEDS_OWNER_APPROVAL,
                                 actor=worker, evidence_ref=evidence_ref)
    return item


def owner_decide(ledger: Ledger, item_id: str, *, approve: bool,
                 evidence_ref: str = SYNTHETIC_EVIDENCE,
                 owner_token: str | None = None,
                 reason: str = "owner rejected synthetic review"):
    if approve:
        return ledger.transition(item_id, State.DONE, actor="james",
                                 evidence_ref=evidence_ref,
                                 owner_token=owner_token)
    if not reason.strip():
        raise ValueError("owner rejection requires a reason")
    detail = reason if reason.startswith("owner rejected") else f"owner rejected: {reason}"
    return ledger.transition(item_id, State.BLOCKED, actor="james",
                             detail=detail, evidence_ref=evidence_ref,
                             owner_token=owner_token)
