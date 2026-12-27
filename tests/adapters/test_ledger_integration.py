"""B3/B4 synthetic adapter-to-ledger integration tests; no live services."""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from dataclasses import replace

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "src"))

from adapters.folder_baseline import FolderBaseline
from adapters.ledger_integration import (
    IntegrationConflict,
    evidence_ref_for_receipt,
    ledger_identity,
    run_adapter_review,
)
from adapters.synthetic_review import (
    MockWorker,
    ReplayConflict,
    ReviewScope,
    ReviewStatus,
    ReviewTask,
    SourceMaterial,
    task_digest,
)
from one.integration import owner_decide
from one.ledger import Ledger, LedgerError, State


FIXTURE_PATH = Path(__file__).with_name("integration_prep_fixtures.json")
FIXTURE_CATALOG = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
CASE_BY_ID = {case["case_id"]: case for case in FIXTURE_CATALOG["cases"]}
SHARED_SOURCES = tuple(
    SourceMaterial(**source) for source in FIXTURE_CATALOG["shared_sources"]
)
# This value is intentionally synthetic and is passed only to the ledger's
# owner-decision path, never to a ReviewTask, adapter, worker, or fixture file.
SYNTHETIC_OWNER_TOKEN = "synthetic-owner-capability-test-only"


def task_from(case_id: str, task_key: str = "task") -> ReviewTask:
    task_record = CASE_BY_ID[case_id][task_key]
    scope_record = task_record["scope"]
    return ReviewTask(
        task_id=task_record["task_id"],
        goal=task_record["goal"],
        sources=SHARED_SOURCES,
        scope=ReviewScope(
            explicitly_granted=scope_record["explicitly_granted"],
            source_ids=tuple(scope_record["source_ids"]),
        ),
    )


class LedgerReviewIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.ledger_path = self.root / "ledger.sqlite"
        self.ledger = Ledger(str(self.ledger_path), owner_token=SYNTHETIC_OWNER_TOKEN)
        self.worker = MockWorker()
        self.folder = FolderBaseline(self.root / "review-folders", self.worker)

    def tearDown(self):
        self.ledger.close()
        self.temp.cleanup()

    def test_completed_adapter_review_waits_for_owner_and_binds_receipt_digest(self):
        case = CASE_BY_ID["successful-review-awaits-owner"]
        task = task_from("successful-review-awaits-owner")
        result = run_adapter_review(self.ledger, self.folder, task)

        self.assertEqual(result.receipt.status, ReviewStatus.COMPLETED)
        self.assertEqual(result.item.state, State.NEEDS_OWNER_APPROVAL)
        self.assertEqual(
            result.evidence_ref,
            f"synthetic://review-receipts/{result.receipt.receipt_digest}",
        )
        self.assertEqual(result.evidence_ref, evidence_ref_for_receipt(result.receipt))
        self.assertEqual(
            self.ledger.receipts(result.item.id)[-1].evidence_ref,
            result.evidence_ref,
        )
        self.assertEqual(len(self.worker.calls), 1)
        self.assertNotIn(SYNTHETIC_OWNER_TOKEN, repr(self.worker.calls))
        persisted = "".join(
            path.read_text(encoding="utf-8")
            for path in (self.root / "review-folders").rglob("*.json")
        )
        self.assertNotIn(SYNTHETIC_OWNER_TOKEN, persisted)
        self.assertNotIn("owner_token", repr(case))

        # A missing capability cannot complete the adapter's review; the same
        # exact evidence succeeds only when the separate synthetic owner path acts.
        with self.assertRaises(LedgerError):
            owner_decide(
                self.ledger,
                result.item.id,
                approve=True,
                evidence_ref=result.evidence_ref,
                owner_token=None,
            )
        self.assertEqual(self.ledger.get_item(result.item.id).state, State.NEEDS_OWNER_APPROVAL)
        done = owner_decide(
            self.ledger,
            result.item.id,
            approve=True,
            evidence_ref=result.evidence_ref,
            owner_token=SYNTHETIC_OWNER_TOKEN,
        )
        self.assertEqual(done.state, State.DONE)

    def test_missing_approval_evidence_does_not_advance_after_synthetic_review(self):
        task = task_from("missing-approval-evidence")
        adapter_receipt = self.folder.run(task)
        self.assertEqual(adapter_receipt.status, ReviewStatus.COMPLETED)

        key, title = ledger_identity(task)
        item = self.ledger.create_item(title, actor="four", idempotency_key=key)
        item = self.ledger.claim(item.id, actor="four")
        receipts_before = self.ledger.receipts(item.id)
        with self.assertRaises(LedgerError):
            self.ledger.transition(
                item.id,
                State.NEEDS_OWNER_APPROVAL,
                actor="four",
                evidence_ref=None,
            )
        self.assertEqual(self.ledger.get_item(item.id).state, State.IN_PROGRESS)
        self.assertEqual(self.ledger.receipts(item.id), receipts_before)
        self.assertEqual(len(self.worker.calls), 1)

    def test_mismatched_owner_evidence_is_refused_without_false_done(self):
        task = task_from("mismatched-owner-evidence")
        result = run_adapter_review(self.ledger, self.folder, task)
        mismatch = CASE_BY_ID["mismatched-owner-evidence"]["owner_decision_evidence_ref"]
        self.assertNotEqual(mismatch, result.evidence_ref)
        receipts_before = self.ledger.receipts(result.item.id)

        with self.assertRaises(LedgerError):
            owner_decide(
                self.ledger,
                result.item.id,
                approve=True,
                evidence_ref=mismatch,
                owner_token=SYNTHETIC_OWNER_TOKEN,
            )
        self.assertEqual(self.ledger.get_item(result.item.id).state, State.NEEDS_OWNER_APPROVAL)
        self.assertEqual(self.ledger.receipts(result.item.id), receipts_before)

    def test_owner_rejection_refusals_preserve_state_and_receipts(self):
        task = task_from("owner-rejects-review")
        result = run_adapter_review(self.ledger, self.folder, task)
        reason = CASE_BY_ID["owner-rejects-review"]["reason"]
        mismatch = "synthetic://not-the-adapter-receipt/owner-rejection"
        receipts_before = self.ledger.receipts(result.item.id)

        refusals = (
            ("missing owner token", None, result.evidence_ref),
            ("wrong owner token", "synthetic-owner-capability-wrong-test-only",
             result.evidence_ref),
            ("mismatched evidence", SYNTHETIC_OWNER_TOKEN, mismatch),
        )
        for label, token, evidence_ref in refusals:
            with self.subTest(refusal=label):
                with self.assertRaises(LedgerError):
                    owner_decide(
                        self.ledger,
                        result.item.id,
                        approve=False,
                        evidence_ref=evidence_ref,
                        owner_token=token,
                        reason=reason,
                    )
                self.assertEqual(
                    self.ledger.get_item(result.item.id).state,
                    State.NEEDS_OWNER_APPROVAL,
                )
                self.assertEqual(self.ledger.receipts(result.item.id), receipts_before)

    def test_owner_rejection_blocks_with_reason_and_keeps_evidence_reference(self):
        task = task_from("owner-rejects-review")
        result = run_adapter_review(self.ledger, self.folder, task)
        reason = CASE_BY_ID["owner-rejects-review"]["reason"]
        blocked = owner_decide(
            self.ledger,
            result.item.id,
            approve=False,
            evidence_ref=result.evidence_ref,
            owner_token=SYNTHETIC_OWNER_TOKEN,
            reason=reason,
        )
        self.assertEqual(blocked.state, State.BLOCKED)
        last_receipt = self.ledger.receipts(result.item.id)[-1]
        expected_detail = reason if reason.startswith("owner rejected") else f"owner rejected: {reason}"
        self.assertEqual(last_receipt.detail, expected_detail)
        self.assertEqual(last_receipt.evidence_ref, result.evidence_ref)
        self.assertNotEqual(blocked.state, State.DONE)
        self.assertEqual(len(self.worker.calls), 1)

    def test_blocked_adapter_result_records_actual_cause_and_never_dispatches(self):
        task = task_from("blocked-review-records-cause")
        result = run_adapter_review(self.ledger, self.folder, task)
        self.assertEqual(result.receipt.status, ReviewStatus.BLOCKED)
        self.assertEqual(result.receipt.block_reason, "permission_denied")
        self.assertEqual(result.item.state, State.BLOCKED)
        self.assertEqual(self.ledger.receipts(result.item.id)[-1].detail, "permission_denied")
        self.assertEqual(self.worker.calls, [])

    def test_completed_receipt_cannot_be_misreported_from_unrelated_terminal_item(self):
        base_task = task_from("successful-review-awaits-owner")
        for state in (State.BLOCKED, State.CANCELLED):
            with self.subTest(state=state.value):
                task = replace(base_task, task_id=f"syn-b-pre-{state.value.lower()}-001")
                self.folder.run(task)
                key, title = ledger_identity(task)
                item = self.ledger.create_item(title, actor="four", idempotency_key=key)
                item = self.ledger.claim(item.id, actor="four")
                if state is State.BLOCKED:
                    item = self.ledger.transition(
                        item.id, State.BLOCKED, actor="james", detail="pre-existing block"
                    )
                else:
                    item = self.ledger.transition(item.id, State.CANCELLED, actor="james")

                with self.assertRaises(IntegrationConflict):
                    run_adapter_review(self.ledger, self.folder, task)
                self.assertEqual(self.ledger.get_item(item.id).state, state)
        self.assertEqual(len(self.worker.calls), 2)

    def test_identical_submission_replays_without_duplicate_dispatch_or_ledger_receipts(self):
        task = task_from("identical-replay")
        first = run_adapter_review(self.ledger, self.folder, task)
        receipt_count = len(self.ledger.receipts(first.item.id))
        second = run_adapter_review(self.ledger, self.folder, task)

        self.assertEqual(second.item.id, first.item.id)
        self.assertEqual(second.item.state, State.NEEDS_OWNER_APPROVAL)
        self.assertEqual(second.receipt.receipt_digest, first.receipt.receipt_digest)
        self.assertEqual(len(self.worker.calls), 1)
        self.assertEqual(len(self.ledger.list_items()), 1)
        self.assertEqual(len(self.ledger.receipts(first.item.id)), receipt_count)

    def test_conflicting_retry_is_rejected_before_duplicate_work_or_dispatch(self):
        first_task = task_from("conflicting-retry", "first_task")
        changed_task = task_from("conflicting-retry", "retry_task")
        first = run_adapter_review(self.ledger, self.folder, first_task)
        receipt_count = len(self.ledger.receipts(first.item.id))

        with self.assertRaises(ReplayConflict):
            self.folder.run(changed_task)
        second_worker = MockWorker()
        second_folder = FolderBaseline(self.root / "other-review-folders", second_worker)
        with self.assertRaises(LedgerError):
            run_adapter_review(self.ledger, second_folder, changed_task)

        self.assertEqual(len(self.ledger.list_items()), 1)
        self.assertEqual(len(self.ledger.receipts(first.item.id)), receipt_count)
        self.assertEqual(len(self.worker.calls), 1)
        self.assertEqual(second_worker.calls, [])

    def test_restart_replays_persisted_adapter_receipt_without_second_worker_call(self):
        task = task_from("restart-recovery")
        first_worker = MockWorker()
        first_folder = FolderBaseline(self.root / "restart-folders", first_worker)
        saved_receipt = first_folder.run(task)  # crash boundary: receipt exists, ledger not yet updated
        self.assertEqual(len(first_worker.calls), 1)
        self.assertEqual(self.ledger.list_items(), [])

        second_worker = MockWorker()
        second_folder = FolderBaseline(self.root / "restart-folders", second_worker)
        integrated = run_adapter_review(self.ledger, second_folder, task)
        self.assertEqual(integrated.receipt.receipt_digest, saved_receipt.receipt_digest)
        self.assertEqual(integrated.item.state, State.NEEDS_OWNER_APPROVAL)
        self.assertEqual(second_worker.calls, [])
        first_item_id = integrated.item.id

        self.ledger.close()
        self.ledger = Ledger(str(self.ledger_path), owner_token=SYNTHETIC_OWNER_TOKEN)
        third_worker = MockWorker()
        third_folder = FolderBaseline(self.root / "restart-folders", third_worker)
        resumed = run_adapter_review(self.ledger, third_folder, task)
        self.assertEqual(resumed.item.id, first_item_id)
        self.assertEqual(resumed.item.state, State.NEEDS_OWNER_APPROVAL)
        self.assertEqual(resumed.evidence_ref, integrated.evidence_ref)
        self.assertEqual(third_worker.calls, [])

        done = owner_decide(
            self.ledger,
            resumed.item.id,
            approve=True,
            evidence_ref=resumed.evidence_ref,
            owner_token=SYNTHETIC_OWNER_TOKEN,
        )
        self.assertEqual(done.state, State.DONE)

    def test_incomplete_folder_recovery_fails_closed_without_redispatch(self):
        task = task_from("incomplete-folder-recovery")
        task_dir = self.root / "incomplete-folders" / task.task_id
        task_dir.mkdir(parents=True)
        (task_dir / "request.json").write_text(
            json.dumps({"request_digest": task_digest(task)}),
            encoding="utf-8",
        )
        worker = MockWorker()
        folder = FolderBaseline(self.root / "incomplete-folders", worker)

        result = run_adapter_review(self.ledger, folder, task)
        self.assertEqual(result.receipt.status, ReviewStatus.BLOCKED)
        self.assertEqual(result.receipt.block_reason, "replay_incomplete")
        self.assertEqual(result.item.state, State.BLOCKED)
        self.assertEqual(worker.calls, [])


if __name__ == "__main__":
    unittest.main()
