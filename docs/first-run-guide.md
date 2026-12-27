# ONE synthetic prototype — first-run guide (A5)

Prerequisites: Python 3.11+, standard library only. No live services,
accounts or data. Work on branch `one/three-core`.

## Run the tests
    PYTHONPATH=src python3 -m unittest discover -s tests -v
Expected: 23 tests OK (17 ledger + 6 integration) at commit 4002ce1
or later on this branch.

## Sample work item, review and owner decision (isolated database)
    rm -f /tmp/one-demo.db
    PYTHONPATH=src ONE_OWNER_TOKEN=demo-owner-token python3 - <<'PY'
    from one.ledger import Ledger
    from one.integration import run_synthetic_review, owner_decide
    led = Ledger('/tmp/one-demo.db', owner_token='demo-owner-token')
    item = run_synthetic_review(led)   # create + claim + submit evidence
    print(item.id, item.state.value)   # NEEDS_OWNER_APPROVAL
    led.close()
    # Restart/recovery: same idempotency key replays the same item.
    led = Ledger('/tmp/one-demo.db', owner_token='demo-owner-token')
    item = run_synthetic_review(led)
    print('after restart', item.id, item.state.value)
    item = owner_decide(led, item.id, approve=True,
                        owner_token='demo-owner-token')
    print(item.state.value)            # DONE
    for r in led.receipts(item.id):
        print(r.actor, r.action, r.evidence_ref or '')
    PY
Expected receipts, in order: james created; four claimed; four
transition IN_PROGRESS->NEEDS_OWNER_APPROVAL with evidence
synthetic://sample-repo/review-report.md; james transition
NEEDS_OWNER_APPROVAL->DONE with the same evidence; james
owner_approval with the same evidence.

## CLI equivalent
    PYTHONPATH=src python3 -m one.shell --db /tmp/one.db create "Review sample change" --key demo-1
    PYTHONPATH=src python3 -m one.shell --db /tmp/one.db list
    # claim / approve-request --evidence <ref> / accept (needs ONE_OWNER_TOKEN)

## Verifying combined branches once Four's adapter arrives
1. Check out `one/three-core` at the exact commit on the Notion A card
   and Four's branch/revision from the B card; record both SHAs.
2. Run each suite separately first (ledger/integration here, adapter
   tests there), then the combined synthetic workflow: one work item,
   evidence-bound owner decision, idempotent/conflicting retry,
   restart/recovery.
3. Unsupported in this round: live GitHub/agents/connectors, real
   authentication, deployment, merge to main. Production trust
   boundary: the owner token is a synthetic fixture capability here;
   production must source owner authority from the owner's
   authenticated session outside worker-accessible paths. Actor labels
   are never authority.
