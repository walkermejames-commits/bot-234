"""Small shared-folder baseline for the same synthetic review contract.

Each task gets one directory. Existing receipts are replayed; an interrupted
folder without a receipt is blocked rather than dispatched twice.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import tempfile

from .synthetic_review import (
    ReplayConflict,
    ReviewReceipt,
    ReviewStatus,
    ReviewTask,
    ReviewWorker,
    SyntheticReviewAdapter,
    scope_digest,
    task_digest,
    task_record_for_review,
)


class CorruptFolderRecord(ValueError):
    """Raised if a persisted synthetic task or receipt is malformed."""


def _atomic_json(path: Path, record: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(record, handle, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


class FolderBaseline:
    """Persist task envelopes and receipts in isolated, task-named folders."""

    def __init__(self, root: str | Path, worker: ReviewWorker):
        self.root = Path(root)
        self.worker = worker

    def run(self, task: ReviewTask) -> ReviewReceipt:
        # The adapter applies the same strict ID rule before any worker call.
        if not isinstance(task.task_id, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", task.task_id
        ):
            raise ValueError("task_id must be a safe 1-64 character identifier")
        request_hash = task_digest(task)
        task_dir = self.root / task.task_id
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            task_dir.mkdir()
            created = True
        except FileExistsError:
            created = False

        request_path = task_dir / "request.json"
        receipt_path = task_dir / "receipt.json"
        if not created:
            if not request_path.is_file():
                return self._blocked(task, request_hash, "replay_incomplete")
            try:
                stored_request = json.loads(request_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as error:
                raise CorruptFolderRecord("persisted request is unreadable") from error
            if stored_request.get("request_digest") != request_hash:
                raise ReplayConflict("task folder already contains different input")
            if receipt_path.is_file():
                try:
                    record = json.loads(receipt_path.read_text(encoding="utf-8"))
                    receipt = ReviewReceipt.from_record(record)
                except (OSError, json.JSONDecodeError, KeyError, TypeError, ValueError) as error:
                    raise CorruptFolderRecord("persisted receipt is invalid") from error
                if receipt.task_id != task.task_id or receipt.request_digest != request_hash:
                    raise CorruptFolderRecord("persisted receipt does not match request")
                return receipt
            # A prior invocation claimed this folder but did not leave a receipt.
            # Do not guess whether it reached a worker; refuse to dispatch again.
            return self._blocked(task, request_hash, "replay_incomplete")

        _atomic_json(
            request_path,
            {
                "schema_version": 1,
                "request_digest": request_hash,
                "task": task_record_for_review(task),
            },
        )
        receipt = SyntheticReviewAdapter(self.worker).review(task)
        _atomic_json(receipt_path, receipt.to_record())
        return receipt

    @staticmethod
    def _blocked(task: ReviewTask, request_hash: str, reason: str) -> ReviewReceipt:
        return ReviewReceipt.create(
            task_id=task.task_id,
            status=ReviewStatus.BLOCKED,
            request_digest=request_hash,
            scope_digest=scope_digest(task.scope),
            block_reason=reason,
        )
