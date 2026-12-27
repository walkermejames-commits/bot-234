# Synthetic review adapters (Workstream B)

This directory contains a synthetic sample-repository/document review prototype. Inputs come only from fictional fixtures in memory or an isolated temporary folder; no live repository, model, tool, network service, personal context, or production credential is read.

`synthetic_review.py` defines typed review tasks, explicit source scope, bounded worker envelopes, a deterministic mock worker, and digest-bearing receipts. Source text is untrusted data; the worker cannot expand scope. Denials, timeouts, worker errors, and invalid/evidence-free results remain `BLOCKED`.

`folder_baseline.py` persists each task and receipt under `<root>/<task_id>/`, atomically writes JSON, replays a matching receipt without dispatch, rejects changed input, and fails closed on incomplete recovery.

`ledger_integration.py` is the B3/B4 bridge to `src/one/ledger.py`. It reserves one stable ledger item per adapter task, claims it as `four`, then runs or replays the folder baseline. A completed receipt is bound to `synthetic://review-receipts/<receipt_digest>` and leaves the item at `NEEDS_OWNER_APPROVAL`; it never marks work `DONE`. A blocked adapter result is recorded as `BLOCKED` with its actual cause. The synthetic owner decision is a separate call through the ledger's owner decision path, and the owner capability is never passed into the adapter or worker.

The folder and ledger are separate stores with no shared transaction. The bridge reserves the ledger item before dispatch and replays a saved folder receipt after restart without a second worker call. If a folder has an incomplete request but no receipt, recovery fails closed as `BLOCKED` with `replay_incomplete`; it does not guess or redispatch. This is a synthetic local integration, not a production coordinator or live integration.

Run the adapter and B integration tests:

```sh
python3 -m unittest discover -s tests/adapters -v
```

Run the complete ledger, A integration, and adapter suite:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -t . -v
```

All sample sources, evidence references, and owner capability values used in tests are synthetic.

