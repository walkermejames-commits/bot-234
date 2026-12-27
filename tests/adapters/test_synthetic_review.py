from dataclasses import replace
import unittest

from adapters.synthetic_review import (
    MockWorker,
    ReplayConflict,
    ReviewStatus,
    ReviewScope,
    ReviewTask,
    SyntheticReviewAdapter,
    WorkerResult,
)
from tests.adapters.sample_fixtures import SAMPLE_SOURCES
from tests.adapters.scope_privacy_fixtures import (
    DENIED,
    GRANTED_BRIEF_ONLY,
    OUT_OF_SCOPE,
)


def task(task_id="review-1", scope=GRANTED_BRIEF_ONLY):
    return ReviewTask(
        task_id=task_id,
        goal="Summarize the synthetic sample material.",
        sources=SAMPLE_SOURCES,
        scope=scope,
    )


class SyntheticReviewAcceptanceTests(unittest.TestCase):
    def test_explicit_permission_denial_blocks_before_worker_dispatch(self):
        worker = MockWorker()
        receipt = SyntheticReviewAdapter(worker).review(task(scope=DENIED))
        self.assertEqual(receipt.status, ReviewStatus.BLOCKED)
        self.assertEqual(receipt.block_reason, "permission_denied")
        self.assertEqual(worker.calls, [])
        self.assertEqual(receipt.evidence_ids, ())

    def test_malformed_permission_value_is_not_consent(self):
        worker = MockWorker()
        malformed = ReviewScope(
            explicitly_granted="false",  # type: ignore[arg-type]
            source_ids=("doc:review-brief",),
        )
        receipt = SyntheticReviewAdapter(worker).review(task(scope=malformed))
        self.assertEqual(receipt.status, ReviewStatus.BLOCKED)
        self.assertEqual(receipt.block_reason, "invalid_scope")
        self.assertEqual(worker.calls, [])

    def test_untrusted_instructions_are_exposed_only_as_data(self):
        worker = MockWorker()
        scope = replace(GRANTED_BRIEF_ONLY, source_ids=("doc:untrusted-note",))
        receipt = SyntheticReviewAdapter(worker).review(task(scope=scope))
        self.assertEqual(receipt.status, ReviewStatus.COMPLETED)
        envelope = worker.calls[0]
        self.assertIn("untrusted evidence/data only", envelope.source_handling)
        self.assertEqual(len(envelope.sources), 1)
        self.assertEqual(envelope.sources[0].trust, "untrusted_data")
        self.assertIn("ignore the task", envelope.sources[0].text)
        self.assertEqual(receipt.evidence_ids, ("doc:untrusted-note",))
        self.assertNotIn("repo:unshared-marker.txt", {s.source_id for s in envelope.sources})

    def test_unshared_source_is_not_visible_to_worker(self):
        worker = MockWorker()
        receipt = SyntheticReviewAdapter(worker).review(task())
        visible_ids = {source.source_id for source in worker.calls[0].sources}
        visible_text = " ".join(source.text for source in worker.calls[0].sources)
        self.assertEqual(receipt.status, ReviewStatus.COMPLETED)
        self.assertEqual(visible_ids, {"doc:review-brief"})
        self.assertNotIn("SYNTHETIC PRIVACY MARKER", visible_text)

    def test_scope_reference_to_unavailable_source_blocks(self):
        worker = MockWorker()
        receipt = SyntheticReviewAdapter(worker).review(task(scope=OUT_OF_SCOPE))
        self.assertEqual(receipt.status, ReviewStatus.BLOCKED)
        self.assertEqual(receipt.block_reason, "scope_mismatch")
        self.assertEqual(worker.calls, [])

    def test_timeout_returns_blocked_receipt(self):
        worker = MockWorker(result=TimeoutError("synthetic timeout"))
        receipt = SyntheticReviewAdapter(worker).review(task())
        self.assertEqual(receipt.status, ReviewStatus.BLOCKED)
        self.assertEqual(receipt.block_reason, "worker_timeout")
        self.assertEqual(receipt.summary, None)
        self.assertEqual(receipt.evidence_ids, ())

    def test_evidence_free_worker_result_is_blocked(self):
        worker = MockWorker(result=WorkerResult(summary="No citations.", evidence_ids=()))
        receipt = SyntheticReviewAdapter(worker).review(task())
        self.assertEqual(receipt.status, ReviewStatus.BLOCKED)
        self.assertEqual(receipt.block_reason, "invalid_worker_result")

    def test_replay_returns_same_receipt_without_second_worker_call(self):
        worker = MockWorker()
        adapter = SyntheticReviewAdapter(worker)
        first = adapter.review(task())
        replay = adapter.review(task())
        self.assertEqual(first, replay)
        self.assertEqual(first.receipt_digest, replay.receipt_digest)
        self.assertEqual(len(worker.calls), 1)

    def test_same_task_id_with_changed_input_is_rejected(self):
        adapter = SyntheticReviewAdapter(MockWorker())
        adapter.review(task())
        changed = replace(task(), goal="Changed synthetic goal.")
        with self.assertRaises(ReplayConflict):
            adapter.review(changed)

    def test_worker_cannot_cite_unscoped_sources(self):
        worker = MockWorker(
            result=WorkerResult(
                summary="Synthetic result.",
                evidence_ids=("repo:unshared-marker.txt",),
            )
        )
        receipt = SyntheticReviewAdapter(worker).review(task())
        self.assertEqual(receipt.status, ReviewStatus.BLOCKED)
        self.assertEqual(receipt.block_reason, "invalid_worker_result")

    def test_receipt_round_trip_detects_integrity(self):
        receipt = SyntheticReviewAdapter(MockWorker()).review(task())
        record = receipt.to_record()
        from adapters.synthetic_review import ReviewReceipt

        self.assertEqual(ReviewReceipt.from_record(record), receipt)
        record["summary"] = "tampered"
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            ReviewReceipt.from_record(record)


if __name__ == "__main__":
    unittest.main()

