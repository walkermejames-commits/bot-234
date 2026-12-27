import json
from pathlib import Path
import tempfile
import unittest

from adapters.folder_baseline import FolderBaseline
from adapters.synthetic_review import MockWorker, ReplayConflict, ReviewStatus, ReviewTask
from tests.adapters.sample_fixtures import SAMPLE_SOURCES
from tests.adapters.scope_privacy_fixtures import GRANTED_BRIEF_ONLY, GRANTED_REPO_ONLY


def task(task_id="folder-a", scope=GRANTED_BRIEF_ONLY, goal="Review sample."):
    return ReviewTask(task_id=task_id, goal=goal, sources=SAMPLE_SOURCES, scope=scope)


class FolderBaselineAcceptanceTests(unittest.TestCase):
    def test_task_records_are_isolated_and_worker_sees_only_each_scope(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            worker = MockWorker()
            baseline = FolderBaseline(Path(temp_dir) / "tasks", worker)
            first = baseline.run(task("folder-a", GRANTED_BRIEF_ONLY))
            second = baseline.run(task("folder-b", GRANTED_REPO_ONLY))
            self.assertEqual(first.status, ReviewStatus.COMPLETED)
            self.assertEqual(second.status, ReviewStatus.COMPLETED)
            self.assertTrue((Path(temp_dir) / "tasks" / "folder-a" / "request.json").is_file())
            self.assertTrue((Path(temp_dir) / "tasks" / "folder-b" / "request.json").is_file())
            first_seen = {item.source_id for item in worker.calls[0].sources}
            second_seen = {item.source_id for item in worker.calls[1].sources}
            self.assertEqual(first_seen, {"doc:review-brief"})
            self.assertEqual(second_seen, {"repo:README.md"})
            first_record = json.loads(
                (Path(temp_dir) / "tasks" / "folder-a" / "request.json").read_text()
            )
            second_record = json.loads(
                (Path(temp_dir) / "tasks" / "folder-b" / "request.json").read_text()
            )
            first_saved_ids = {
                source["source_id"] for source in first_record["task"]["sources"]
            }
            self.assertEqual(first_saved_ids, {"doc:review-brief"})
            self.assertNotIn("SYNTHETIC PRIVACY MARKER", json.dumps(first_record))
            self.assertNotEqual(first_record["request_digest"], second_record["request_digest"])

    def test_safe_replay_after_new_baseline_instance_does_not_dispatch_again(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            worker = MockWorker()
            root = Path(temp_dir) / "tasks"
            first = FolderBaseline(root, worker).run(task())
            replay = FolderBaseline(root, worker).run(task())
            self.assertEqual(first, replay)
            self.assertEqual(len(worker.calls), 1)

    def test_changed_input_under_existing_folder_is_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            worker = MockWorker()
            baseline = FolderBaseline(Path(temp_dir) / "tasks", worker)
            baseline.run(task())
            with self.assertRaises(ReplayConflict):
                baseline.run(task(goal="Changed sample goal."))
            self.assertEqual(len(worker.calls), 1)

    def test_timeout_receipt_is_persisted_and_replayed_without_dispatch(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            worker = MockWorker(result=TimeoutError("synthetic timeout"))
            root = Path(temp_dir) / "tasks"
            blocked = FolderBaseline(root, worker).run(task())
            replayed = FolderBaseline(root, worker).run(task())
            self.assertEqual(blocked.status, ReviewStatus.BLOCKED)
            self.assertEqual(blocked.block_reason, "worker_timeout")
            self.assertEqual(replayed, blocked)
            self.assertEqual(len(worker.calls), 1)

    def test_incomplete_existing_folder_blocks_without_worker_dispatch(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir) / "tasks"
            task_dir = root / "folder-a"
            task_dir.mkdir(parents=True)
            worker = MockWorker()
            receipt = FolderBaseline(root, worker).run(task())
            self.assertEqual(receipt.status, ReviewStatus.BLOCKED)
            self.assertEqual(receipt.block_reason, "replay_incomplete")
            self.assertEqual(worker.calls, [])


if __name__ == "__main__":
    unittest.main()

