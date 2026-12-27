"""Tests for the ONE ledger core (Workstream A).

Run: PYTHONPATH=src python -m unittest discover -s tests -v
"""

import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from one.ledger import Ledger, LedgerError, State  # noqa: E402


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.ledger = Ledger(":memory:", owner_token="owner-secret")

    def tearDown(self):
        self.ledger.close()

    def _item_in_progress(self):
        item = self.ledger.create_item("Review sample change", actor="james")
        return self.ledger.claim(item.id, actor="three")

    def test_happy_path_to_done_with_evidence_and_approval(self):
        item = self._item_in_progress()
        item = self.ledger.transition(
            item.id, State.NEEDS_OWNER_APPROVAL, actor="three",
            evidence_ref="reports/review.md")
        item = self.ledger.transition(
            item.id, State.DONE, actor="james",
            evidence_ref="reports/review.md", owner_token="owner-secret")
        self.assertEqual(item.state, State.DONE)
        actions = [r.action for r in self.ledger.receipts(item.id)]
        self.assertIn("owner_approval", actions)

    def test_done_refused_without_evidence(self):
        item = self._item_in_progress()
        self.ledger.transition(item.id, State.NEEDS_OWNER_APPROVAL, actor="three",
            evidence_ref="reports/review.md")
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.DONE, actor="james",
                                   owner_approved=True)
        self.assertEqual(self.ledger.get_item(item.id).state,
                         State.NEEDS_OWNER_APPROVAL)

    def test_done_refused_without_owner_approval(self):
        item = self._item_in_progress()
        self.ledger.transition(item.id, State.NEEDS_OWNER_APPROVAL, actor="three",
            evidence_ref="reports/review.md")
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.DONE, actor="three",
                                   evidence_ref="reports/review.md")

    def test_invalid_transition_refused(self):
        item = self.ledger.create_item("Skip ahead", actor="james")
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.DONE, actor="james",
                                   evidence_ref="x", owner_approved=True)

    def test_atomic_claim_exactly_one_winner(self):
        item = self.ledger.create_item("Contested", actor="james")
        self.ledger.claim(item.id, actor="three")
        with self.assertRaises(LedgerError):
            self.ledger.claim(item.id, actor="four")

    def test_idempotent_create_does_not_duplicate(self):
        a = self.ledger.create_item("Same request", actor="james",
                                    idempotency_key="req-1")
        b = self.ledger.create_item("Same request", actor="james",
                                    idempotency_key="req-1")
        self.assertEqual(a.id, b.id)
        self.assertEqual(len(self.ledger.list_items()), 1)

    def test_blocked_requires_actual_cause(self):
        item = self._item_in_progress()
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.BLOCKED, actor="three")
        item = self.ledger.transition(item.id, State.BLOCKED, actor="three",
                                      detail="simulated timeout")
        self.assertEqual(item.state, State.BLOCKED)
        # Blocked work can resume; it never silently completes.
        item = self.ledger.transition(item.id, State.IN_PROGRESS, actor="three")
        self.assertEqual(item.state, State.IN_PROGRESS)

    def test_cancel_is_terminal(self):
        item = self._item_in_progress()
        item = self.ledger.transition(item.id, State.CANCELLED, actor="james")
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.IN_PROGRESS, actor="three")

    def test_receipts_are_append_only(self):
        item = self._item_in_progress()
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger._db.execute(
                "UPDATE receipts SET detail = 'rewritten' WHERE item_id = ?",
                (item.id,))
        self.ledger._db.rollback()
        with self.assertRaises(sqlite3.IntegrityError):
            self.ledger._db.execute(
                "DELETE FROM receipts WHERE item_id = ?", (item.id,))
        self.ledger._db.rollback()

    def test_worker_cannot_self_approve_with_flag(self):
        item = self._item_in_progress()
        self.ledger.transition(item.id, State.NEEDS_OWNER_APPROVAL,
                               actor="three", evidence_ref="reports/review.md")
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.DONE, actor="three",
                                   evidence_ref="reports/review.md",
                                   owner_approved=True)

    def test_done_rejected_when_evidence_differs_from_submitted(self):
        item = self._item_in_progress()
        self.ledger.transition(item.id, State.NEEDS_OWNER_APPROVAL,
                               actor="three", evidence_ref="reports/review.md")
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.DONE, actor="james",
                                   evidence_ref="reports/other.md",
                                   owner_approved=True)

    def test_approval_request_requires_evidence(self):
        item = self._item_in_progress()
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.NEEDS_OWNER_APPROVAL,
                                   actor="three")

    def test_idempotency_key_conflicting_goal_rejected(self):
        self.ledger.create_item("Original goal", actor="james",
                                idempotency_key="req-2")
        with self.assertRaises(LedgerError):
            self.ledger.create_item("Different goal", actor="james",
                                    idempotency_key="req-2")
        self.assertEqual(len(self.ledger.list_items()), 1)

    def test_actor_label_james_without_token_cannot_accept(self):
        item = self._item_in_progress()
        self.ledger.transition(item.id, State.NEEDS_OWNER_APPROVAL,
                               actor="three", evidence_ref="reports/review.md")
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.DONE, actor="james",
                                   evidence_ref="reports/review.md",
                                   owner_approved=True)
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.DONE, actor="james",
                                   evidence_ref="reports/review.md",
                                   owner_token="wrong-token")

    def test_state_change_between_submission_and_decision_blocks_done(self):
        item = self._item_in_progress()
        self.ledger.transition(item.id, State.NEEDS_OWNER_APPROVAL,
                               actor="three", evidence_ref="reports/review.md")
        self.ledger.transition(item.id, State.CANCELLED, actor="james")
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.DONE, actor="james",
                                   evidence_ref="reports/review.md",
                                   owner_token="owner-secret")
        self.assertEqual(self.ledger.get_item(item.id).state, State.CANCELLED)

    def test_block_between_submission_and_decision_blocks_done(self):
        item = self._item_in_progress()
        self.ledger.transition(item.id, State.NEEDS_OWNER_APPROVAL,
                               actor="three", evidence_ref="reports/review.md")
        self.ledger.transition(item.id, State.BLOCKED, actor="three",
                               detail="evidence withdrawn")
        with self.assertRaises(LedgerError):
            self.ledger.transition(item.id, State.DONE, actor="james",
                                   evidence_ref="reports/review.md",
                                   owner_token="owner-secret")

    def test_restart_resumes_without_duplicate_completion(self):
        import tempfile, os
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "one.db")
            first = Ledger(path, owner_token="owner-secret")
            item = first.create_item("Survive restart", actor="james",
                                     idempotency_key="req-9")
            first.claim(item.id, actor="three")
            first.close()
            second = Ledger(path)
            replay = second.create_item("Survive restart", actor="james",
                                        idempotency_key="req-9")
            self.assertEqual(replay.id, item.id)
            self.assertEqual(replay.state, State.IN_PROGRESS)
            self.assertEqual(len(second.list_items()), 1)
            second.close()


if __name__ == "__main__":
    unittest.main()
