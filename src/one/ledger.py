"""Tiny deterministic SQLite-backed state/receipt ledger for ONE.

Design rules (from Two's consolidation, 27 Dec 2026):
- A compact typed work item is authoritative; the transcript is not.
- State changes only through explicit, validated transitions.
- DONE requires attached evidence and a recorded owner approval.
- Receipts are append-only and store references/concise outcomes,
  never secrets or private content.
- Claims are atomic; retries with the same idempotency key do not
  duplicate work.
- A blocked item records its actual cause; there is no false DONE.

Standard library only. No network, no model calls, no credentials.
"""

from __future__ import annotations

import enum
import sqlite3
import time
import uuid
from dataclasses import dataclass


class State(enum.Enum):
    QUEUED = "QUEUED"
    IN_PROGRESS = "IN_PROGRESS"
    NEEDS_OWNER_APPROVAL = "NEEDS_OWNER_APPROVAL"
    BLOCKED = "BLOCKED"
    DONE = "DONE"
    CANCELLED = "CANCELLED"


# The whole state machine, in one place. Anything not listed is refused.
TRANSITIONS: dict[State, frozenset[State]] = {
    State.QUEUED: frozenset({State.IN_PROGRESS, State.CANCELLED}),
    State.IN_PROGRESS: frozenset(
        {State.NEEDS_OWNER_APPROVAL, State.BLOCKED, State.CANCELLED}
    ),
    State.NEEDS_OWNER_APPROVAL: frozenset(
        {State.DONE, State.IN_PROGRESS, State.BLOCKED, State.CANCELLED}
    ),
    State.BLOCKED: frozenset({State.IN_PROGRESS, State.CANCELLED}),
    State.DONE: frozenset(),
    State.CANCELLED: frozenset(),
}


class LedgerError(Exception):
    """A refused operation: invalid transition, missing evidence, etc."""


@dataclass(frozen=True)
class WorkItem:
    id: str
    title: str
    state: State
    assignee: str | None
    created_at: float
    updated_at: float


@dataclass(frozen=True)
class Receipt:
    id: int
    item_id: str
    actor: str
    action: str
    detail: str
    evidence_ref: str | None
    created_at: float


_SCHEMA = """
CREATE TABLE IF NOT EXISTS work_items (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    state TEXT NOT NULL,
    assignee TEXT,
    idempotency_key TEXT UNIQUE,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL REFERENCES work_items(id),
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT '',
    evidence_ref TEXT,
    created_at REAL NOT NULL
);
-- Receipts are append-only, enforced by the database, not by convention.
CREATE TRIGGER IF NOT EXISTS receipts_no_update
BEFORE UPDATE ON receipts
BEGIN SELECT RAISE(ABORT, 'receipts are append-only'); END;
CREATE TRIGGER IF NOT EXISTS receipts_no_delete
BEFORE DELETE ON receipts
BEGIN SELECT RAISE(ABORT, 'receipts are append-only'); END;
"""


class Ledger:
    """One local coordinator's ledger. `path` may be ':memory:' for tests.

    Trust boundary: `owner` is only a label. Owner authority is the
    `owner_token` capability, held by the owner's decision path and
    never given to workers. Accepting work as DONE requires presenting
    that token plus the exact evidence submitted for approval; a
    caller-provided actor label or approval flag is never sufficient.
    In this synthetic slice the token is explicit fixture identity;
    a real deployment must source it from the owner's authenticated
    session, outside worker-accessible code paths.
    """

    def __init__(self, path: str = ":memory:", owner: str = "james",
                 owner_token: str | None = None) -> None:
        self.owner = owner
        self._owner_token = owner_token
        self._db = sqlite3.connect(path)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_SCHEMA)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    # -- creation ------------------------------------------------------
    def create_item(
        self,
        title: str,
        actor: str,
        idempotency_key: str | None = None,
    ) -> WorkItem:
        """Create a QUEUED work item. Replaying the same idempotency key
        returns the existing item instead of duplicating work."""
        if not title.strip():
            raise LedgerError("title must not be empty")
        now = time.time()
        item_id = uuid.uuid4().hex
        try:
            with self._db:
                self._db.execute(
                    "INSERT INTO work_items VALUES (?,?,?,?,?,?,?)",
                    (item_id, title, State.QUEUED.value, None,
                     idempotency_key, now, now),
                )
                self._receipt(item_id, actor, "created", title)
        except sqlite3.IntegrityError:
            if idempotency_key is None:
                raise
            row = self._db.execute(
                "SELECT * FROM work_items WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
            existing = self._to_item(row)
            if existing.title != title:
                raise LedgerError(
                    "idempotency key already used for a different goal: "
                    f"{existing.title!r} != {title!r}"
                )
            return existing
        return self.get_item(item_id)

    # -- reads ---------------------------------------------------------
    def get_item(self, item_id: str) -> WorkItem:
        row = self._db.execute(
            "SELECT * FROM work_items WHERE id = ?", (item_id,)
        ).fetchone()
        if row is None:
            raise LedgerError(f"unknown work item: {item_id}")
        return self._to_item(row)

    def list_items(self, state: State | None = None) -> list[WorkItem]:
        if state is None:
            rows = self._db.execute(
                "SELECT * FROM work_items ORDER BY created_at"
            ).fetchall()
        else:
            rows = self._db.execute(
                "SELECT * FROM work_items WHERE state = ? ORDER BY created_at",
                (state.value,),
            ).fetchall()
        return [self._to_item(r) for r in rows]

    def receipts(self, item_id: str) -> list[Receipt]:
        self.get_item(item_id)  # raises for unknown item
        rows = self._db.execute(
            "SELECT * FROM receipts WHERE item_id = ? ORDER BY id", (item_id,)
        ).fetchall()
        return [
            Receipt(r["id"], r["item_id"], r["actor"], r["action"],
                    r["detail"], r["evidence_ref"], r["created_at"])
            for r in rows
        ]

    # -- transitions ---------------------------------------------------
    def claim(self, item_id: str, actor: str) -> WorkItem:
        """Atomically claim a QUEUED item. Exactly one claimant wins."""
        with self._db:
            cur = self._db.execute(
                "UPDATE work_items SET state = ?, assignee = ?, updated_at = ? "
                "WHERE id = ? AND state = ?",
                (State.IN_PROGRESS.value, actor, time.time(),
                 item_id, State.QUEUED.value),
            )
            if cur.rowcount != 1:
                item = self.get_item(item_id)
                raise LedgerError(
                    f"cannot claim item in state {item.state.value}"
                    + (f" (assignee: {item.assignee})" if item.assignee else "")
                )
            self._receipt(item_id, actor, "claimed", "")
        return self.get_item(item_id)

    def transition(
        self,
        item_id: str,
        to: State,
        actor: str,
        detail: str = "",
        evidence_ref: str | None = None,
        owner_approved: bool = False,
        owner_token: str | None = None,
    ) -> WorkItem:
        """Move an item through the state machine, recording a receipt.

        DONE additionally requires the owner capability token and an
        evidence reference exactly matching the evidence submitted when
        approval was requested. `actor` labels and `owner_approved`
        flags are never trusted. The evidence/state check and the state
        update run in one immediate transaction, so approval cannot
        race a state or evidence change. BLOCKED requires the cause.
        """
        self._db.execute("BEGIN IMMEDIATE")
        try:
            return self._transition_locked(item_id, to, actor, detail,
                                           evidence_ref, owner_token)
        except Exception:
            self._db.rollback()
            raise

    def _transition_locked(self, item_id, to, actor, detail,
                           evidence_ref, owner_token) -> WorkItem:
        item = self.get_item(item_id)
        if to not in TRANSITIONS[item.state]:
            raise LedgerError(
                f"invalid transition {item.state.value} -> {to.value}"
            )
        if to is State.NEEDS_OWNER_APPROVAL and not evidence_ref:
            raise LedgerError(
                "requesting owner approval requires the evidence reference "
                "the owner will decide on"
            )
        if to is State.DONE:
            if not self._owner_token or owner_token != self._owner_token:
                raise LedgerError(
                    "DONE requires the owner capability token; an actor "
                    "label is not owner authority"
                )
            if not evidence_ref:
                raise LedgerError("DONE requires an evidence reference")
            submitted = self._submitted_evidence(item_id)
            if submitted is None:
                raise LedgerError(
                    "no evidence was submitted for approval on this item"
                )
            if evidence_ref != submitted:
                raise LedgerError(
                    "evidence does not match the evidence submitted for "
                    f"approval: {evidence_ref!r} != {submitted!r}"
                )
        if to is State.BLOCKED and not detail.strip():
            raise LedgerError("BLOCKED requires the actual cause")
        if to is State.BLOCKED and detail.startswith("owner rejected"):
            # Owner rejection is a trusted-owner decision: same token and
            # evidence binding as approval. Ordinary worker blocking
            # (any other cause) stays separate and needs no token.
            if not self._owner_token or owner_token != self._owner_token:
                raise LedgerError(
                    "owner rejection requires the owner capability token")
            submitted = self._submitted_evidence(item_id)
            if not evidence_ref or evidence_ref != submitted:
                raise LedgerError(
                    "owner rejection evidence must match submitted evidence")
        with self._db:
            cur = self._db.execute(
                "UPDATE work_items SET state = ?, updated_at = ? "
                "WHERE id = ? AND state = ?",
                (to.value, time.time(), item_id, item.state.value),
            )
            if cur.rowcount != 1:
                raise LedgerError("item changed concurrently; re-read and retry")
            self._receipt(
                item_id, actor, f"transition:{item.state.value}->{to.value}",
                detail, evidence_ref,
            )
            if to is State.DONE:
                self._receipt(item_id, actor, "owner_approval",
                              "owner accepted with evidence", evidence_ref)
        return self.get_item(item_id)

    # -- internals -----------------------------------------------------
    def _submitted_evidence(self, item_id: str) -> str | None:
        """Evidence bound to the latest approval request for this item."""
        row = self._db.execute(
            "SELECT evidence_ref FROM receipts WHERE item_id = ? "
            "AND action = ? ORDER BY id DESC LIMIT 1",
            (item_id, f"transition:{State.IN_PROGRESS.value}->"
                      f"{State.NEEDS_OWNER_APPROVAL.value}"),
        ).fetchone()
        return row["evidence_ref"] if row else None

    def _receipt(self, item_id, actor, action, detail, evidence_ref=None):
        self._db.execute(
            "INSERT INTO receipts (item_id, actor, action, detail, "
            "evidence_ref, created_at) VALUES (?,?,?,?,?,?)",
            (item_id, actor, action, detail, evidence_ref, time.time()),
        )

    @staticmethod
    def _to_item(row: sqlite3.Row) -> WorkItem:
        return WorkItem(
            id=row["id"], title=row["title"], state=State(row["state"]),
            assignee=row["assignee"], created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
