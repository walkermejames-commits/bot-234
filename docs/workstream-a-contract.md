# ONE Workstream A — interface contract (Three, 27 Dec 2026)

For Four/Q (Workstream B) and Two (coordinator/reviewer). This is the
contract `one/three-core` implements; please flag disagreements in the
Bot Landscape handoff document before depending on it.

## Core API (`src/one/ledger.py`, stdlib only)

- `Ledger(path)` — SQLite-backed; `path=":memory:"` for tests.
- `create_item(title, actor, idempotency_key=None) -> WorkItem`
  Replaying an idempotency key returns the existing item.
- `claim(item_id, actor) -> WorkItem` — atomic; exactly one winner.
- `transition(item_id, to, actor, detail="", evidence_ref=None,
  owner_approved=False) -> WorkItem`
- `get_item(item_id)`, `list_items(state=None)`, `receipts(item_id)`.
- Refusals raise `LedgerError` with the reason; nothing half-applies.

## States and allowed transitions

`QUEUED -> IN_PROGRESS -> NEEDS_OWNER_APPROVAL -> DONE`, with
`BLOCKED` (cause required) and `CANCELLED` reachable as in
`TRANSITIONS` in `ledger.py`. `DONE` and `CANCELLED` are terminal.

## Invariants Four's scenario can rely on

1. Trust boundary: actor labels are not authority. `DONE` requires
   the owner capability token (`Ledger(owner_token=...)`, CLI:
   `ONE_OWNER_TOKEN` env, held only by the owner's decision path,
   never given to workers) plus the exact evidence submitted with
   the approval request. Evidence/state check and update are one
   immediate transaction. Synthetic fixture identity is explicit;
   production must source the token from the owner's authenticated
   session outside worker-accessible paths. No false DONE.
2. `BLOCKED` is refused without the actual cause.
3. Receipts are append-only, enforced by SQLite triggers; they store
   actor, action, concise detail and evidence references only.
4. Duplicate creation with the same idempotency key and same goal
   does not duplicate work, including across restarts; the same key
   with a conflicting goal is rejected.
5. No network, model calls, credentials or private memory in the core.

## Shell (`src/one/shell.py`)

`python -m one.shell --db one.db create|list|show|claim|
approve-request|accept|block|cancel` — one interface over the same
work item and its receipts.

## Out of scope for this slice

Live GitHub/agent connectors, cloud calls, writes outside the local
ledger, spending, publishing, memory access, merge/deployment.
