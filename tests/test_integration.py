import os, sys, tempfile, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from one.ledger import Ledger, LedgerError, State
from one.integration import run_synthetic_review, owner_decide, SYNTHETIC_EVIDENCE

class IntegrationTest(unittest.TestCase):
    def setUp(self):
        self.ledger = Ledger(":memory:", owner_token="owner-secret")
    def tearDown(self):
        self.ledger.close()
    def test_successful_approval(self):
        item = run_synthetic_review(self.ledger)
        item = owner_decide(self.ledger, item.id, approve=True,
                            owner_token="owner-secret")
        self.assertEqual(item.state, State.DONE)
    def test_rejected_approval(self):
        item = run_synthetic_review(self.ledger)
        item = owner_decide(self.ledger, item.id, approve=False,
                            owner_token="owner-secret")
        self.assertEqual(item.state, State.BLOCKED)
    def test_missing_or_mismatched_evidence_refused(self):
        item = run_synthetic_review(self.ledger)
        with self.assertRaises(LedgerError):
            owner_decide(self.ledger, item.id, approve=True,
                         evidence_ref="synthetic://other.md",
                         owner_token="owner-secret")
    def test_rejection_requires_owner_token_and_evidence(self):
        item = run_synthetic_review(self.ledger)
        with self.assertRaises(LedgerError):
            owner_decide(self.ledger, item.id, approve=False)
        with self.assertRaises(LedgerError):
            owner_decide(self.ledger, item.id, approve=False,
                         evidence_ref="synthetic://other.md",
                         owner_token="owner-secret")
    def test_worker_blocking_remains_separate(self):
        item = run_synthetic_review(self.ledger)
        item = self.ledger.transition(item.id, State.BLOCKED, actor="four",
                                      detail="adapter timeout")
        self.assertEqual(item.state, State.BLOCKED)
    def test_worker_cannot_decide(self):
        item = run_synthetic_review(self.ledger)
        with self.assertRaises(LedgerError):
            owner_decide(self.ledger, item.id, approve=True,
                         owner_token=None)
    def test_conflicting_retry_rejected_idempotent_retry_ok(self):
        a = run_synthetic_review(self.ledger)
        b = run_synthetic_review(self.ledger)
        self.assertEqual(a.id, b.id)
        with self.assertRaises(LedgerError):
            self.ledger.create_item("Different goal", actor="james",
                                    idempotency_key="synthetic-review-1")
    def test_restart_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "one.db")
            first = Ledger(path, owner_token="owner-secret")
            item = run_synthetic_review(first); first.close()
            second = Ledger(path, owner_token="owner-secret")
            again = run_synthetic_review(second)
            self.assertEqual(again.id, item.id)
            done = owner_decide(second, item.id, approve=True,
                                owner_token="owner-secret")
            self.assertEqual(done.state, State.DONE)
            second.close()
if __name__ == "__main__":
    unittest.main()
