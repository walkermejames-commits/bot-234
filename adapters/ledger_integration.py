"""Synthetic-only bridge from the review adapter to the ONE SQLite ledger.

The adapter and worker never receive the owner capability. A completed
adapter receipt creates an approval request, not a DONE item; a separate
owner decision is required for completion.
"""
from __future__ import annotations

from dataclasses import dataclass
import re

from .folder_baseline import FolderBaseline
from .synthetic_review import ReviewReceipt, ReviewStatus, ReviewTask, task_digest
from one.ledger import Ledger, State, WorkItem

_TASK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_APPROVAL_ACTION = "transition:IN_PROGRESS->NEEDS_OWNER_APPROVAL"
_BLOCK_ACTION = "transition:IN_PROGRESS->BLOCKED"


class IntegrationConflict(ValueError):
    """The persisted adapter receipt and ledger state do not agree."""


@dataclass(frozen=True)
class IntegratedReview:
    """Adapter result plus its ledger work item and stable evidence reference."""

    receipt: ReviewReceipt
    item: WorkItem
    evidence_ref: str | None


def ledger_identity(task: ReviewTask) -> tuple[str, str]:
    """Use task ID for dedupe and scoped request digest to reject changed input."""
    if not isinstance(task.task_id, str) or not _TASK_ID.fullmatch(task.task_id):
        raise ValueError("task_id must be a safe 1-64 character identifier")
    digest = task_digest(task)
    return (
        f"synthetic-review:{task.task_id}",
        f"Synthetic review {task.task_id} [{digest}]",
    )


def evidence_ref_for_receipt(receipt: ReviewReceipt) -> str:
    """Return a synthetic, stable reference bound to the persisted receipt digest."""
    return f"synthetic://review-receipts/{receipt.receipt_digest}"


def _latest_receipt_ref(ledger: Ledger, item_id: str, action: str) -> str | None:
    matches = [receipt for receipt in ledger.receipts(item_id) if receipt.action == action]
    return matches[-1].evidence_ref if matches else None


def run_adapter_review(
    ledger: Ledger,
    folder: FolderBaseline,
    task: ReviewTask,
) -> IntegratedReview:
    """Persist, run/replay, and bind one synthetic adapter review to the ledger.

    The ledger identity is reserved before adapter dispatch. The folder baseline
    persists the receipt before it is submitted to the ledger, so a restart can
    replay that receipt without a second worker call. There is no cross-store
    transaction: an incomplete folder fails closed as BLOCKED.
    """
    idempotency_key, title = ledger_identity(task)
    item = ledger.create_item(title, actor="four", idempotency_key=idempotency_key)
    if item.state is State.QUEUED:
        item = ledger.claim(item.id, actor="four")

    receipt = folder.run(task)
    expected_request_digest = task_digest(task)
    if receipt.task_id != task.task_id or receipt.request_digest != expected_request_digest:
        raise IntegrationConflict("adapter receipt does not match the requested task")

    if receipt.status is ReviewStatus.BLOCKED:
        cause = receipt.block_reason
        if not isinstance(cause, str) or not cause.strip():
            raise IntegrationConflict("blocked adapter receipt has no actual cause")
        if item.state is State.IN_PROGRESS:
            item = ledger.transition(
                item.id,
                State.BLOCKED,
                actor="four",
                detail=cause,
            )
        elif item.state is State.BLOCKED:
            blocked_receipts = [
                entry for entry in ledger.receipts(item.id)
                if entry.action == _BLOCK_ACTION
            ]
            if blocked_receipts and blocked_receipts[-1].detail != cause:
                raise IntegrationConflict("blocked cause differs from the ledger receipt")
        else:
            raise IntegrationConflict(
                f"blocked adapter receipt conflicts with ledger state {item.state.value}"
            )
        return IntegratedReview(receipt=receipt, item=item, evidence_ref=None)

    if receipt.status is not ReviewStatus.COMPLETED:
        raise IntegrationConflict(f"unsupported adapter status: {receipt.status!r}")

    evidence_ref = evidence_ref_for_receipt(receipt)
    if item.state is State.IN_PROGRESS:
        item = ledger.transition(
            item.id,
            State.NEEDS_OWNER_APPROVAL,
            actor="four",
            evidence_ref=evidence_ref,
        )
    elif item.state in {State.NEEDS_OWNER_APPROVAL, State.DONE}:
        stored_ref = _latest_receipt_ref(ledger, item.id, _APPROVAL_ACTION)
        if stored_ref != evidence_ref:
            raise IntegrationConflict("ledger approval evidence does not match the adapter receipt")
    elif item.state in {State.BLOCKED, State.CANCELLED}:
        stored_ref = _latest_receipt_ref(ledger, item.id, _APPROVAL_ACTION)
        if stored_ref is None:
            raise IntegrationConflict(
                "terminal ledger state has no approval receipt for this adapter result"
            )
        if stored_ref != evidence_ref:
            raise IntegrationConflict("terminal ledger evidence does not match the adapter receipt")
    else:
        raise IntegrationConflict(f"unexpected ledger state: {item.state.value}")

    return IntegratedReview(receipt=receipt, item=item, evidence_ref=evidence_ref)

