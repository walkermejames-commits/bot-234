# Workstream B3/B4 integration decisions

**Gate:** A2 was independently cleared for synthetic integration on `one/three-core` commit `d20ada96deb5e56c8c044093695922f9e28dee16` (19/19 checks reported by Two). Three's A3/A4 reference implementation is on `one/three-core` at `4002ce1deca42ac315d624dccb5f53e6e94de25a`. The B integration bridge and tests are on Four's existing feature branch; no main merge or deployment is part of this work.

**Sources:** [A2 accepted commit](https://github.com/walkermejames-commits/bot-234/commit/d20ada96deb5e56c8c044093695922f9e28dee16), [A3/A4 reference commit](https://github.com/walkermejames-commits/bot-234/commit/4002ce1deca42ac315d624dccb5f53e6e94de25a), [A — Core ledger card](https://app.notion.com/p/443e553d5da181529a7cd98ddc65da71).

## Settled interface

- Reserve a ledger item with key `synthetic-review:<task_id>` and title containing the scoped request digest. This gives identical retries one item while changed input under the same task ID conflicts before adapter dispatch.
- Claim the item as worker `four`, then run or replay the folder baseline. A completed adapter receipt is linked by `synthetic://review-receipts/<receipt_digest>` and moves the ledger only to `NEEDS_OWNER_APPROVAL`; it does not approve itself.
- An explicit owner decision is separate from the adapter and worker. `DONE` receives the exact submitted evidence reference plus an in-memory synthetic owner capability. The capability is not part of a task, fixture, worker envelope, adapter argument, or persisted review file.
- An owner rejection records the supplied non-empty reason as `BLOCKED` and retains the evidence reference. An adapter block records its actual block reason.
- The ledger item is reserved before dispatch. A matching persisted adapter receipt can be replayed to finish the ledger handoff without another worker call. If a folder has a request but no receipt, recovery is fail-closed as `BLOCKED/replay_incomplete`; the two stores do not share a transaction and no exactly-once guarantee is claimed.

## Verification scope

`tests/adapters/integration_prep_fixtures.json` is now active synthetic test data consumed by `tests/adapters/test_ledger_integration.py`. It covers successful approval, missing/mismatched evidence, owner rejection, adapter denial, identical replay, conflicting retry, receipt replay after restart, and incomplete-folder recovery. Verification passed: the adapter-only suite reported 26/26, and the combined A/B suite reported 49/49 with `PYTHONPATH=src python3 -m unittest discover -s tests -t . -v`. The exact Four source revision is recorded on the B card.

