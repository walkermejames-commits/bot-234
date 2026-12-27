# Ledger-to-review adapter contract (A3, for Four/Q B3/B4)

- Adapter creates one work item per synthetic review with a stable
  idempotency key; same key + same goal replays, conflicting goal is
  rejected.
- Adapter claims as its worker label, then requests approval with the
  exact evidence reference it produced. Missing evidence is refused.
- Only the owner capability token can accept (DONE), bound to that
  exact evidence; worker labels/flags are not authority. Rejection
  moves the item to BLOCKED with the owner's reason.
- State/evidence checks are atomic; cancel/block between submission
  and decision blocks DONE. Receipts are append-only evidence.
- Fixture: `src/one/integration.py` (`run_synthetic_review`,
  `owner_decide`), tests `tests/test_integration.py` covering
  approval, rejection, mismatched evidence, worker decision refusal,
  idempotent/conflicting retry and restart recovery. Synthetic only.
