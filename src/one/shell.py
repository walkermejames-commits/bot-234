"""Minimal one-interface shell for ONE (Workstream A).

One conversation-shaped surface over the ledger: create, list, show,
claim, block, request approval, accept, cancel. This is the smallest
shell that proves the three views (assistant, assignments, evidence)
are views of the same work item. No network, no model calls.

Usage:
    python -m one.shell --db one.db create "Review sample change"
    python -m one.shell --db one.db list
    python -m one.shell --db one.db show <item-id>
    python -m one.shell --db one.db claim <item-id> --actor three
    python -m one.shell --db one.db approve-request <item-id> --actor three --evidence report.md
    ONE_OWNER_TOKEN=... python -m one.shell --db one.db accept <item-id> --evidence report.md
    python -m one.shell --db one.db block <item-id> --actor three --cause "timeout"
    python -m one.shell --db one.db cancel <item-id> --actor james
"""

from __future__ import annotations

import argparse
import os
import sys

from .ledger import Ledger, LedgerError, State, WorkItem


def _show(ledger: Ledger, item: WorkItem) -> str:
    lines = [
        f"{item.id}  [{item.state.value}]  {item.title}"
        + (f"  (assignee: {item.assignee})" if item.assignee else "")
    ]
    for r in ledger.receipts(item.id):
        ev = f"  evidence: {r.evidence_ref}" if r.evidence_ref else ""
        lines.append(f"  - {r.actor}: {r.action} {r.detail}{ev}".rstrip())
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="one", description="ONE local coordinator shell")
    p.add_argument("--db", default="one.db", help="SQLite ledger path")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("create"); c.add_argument("title")
    c.add_argument("--actor", default="james")
    c.add_argument("--key", default=None, help="idempotency key")
    sub.add_parser("list")
    for name in ("show", "claim", "approve-request", "accept", "block", "cancel"):
        sp = sub.add_parser(name); sp.add_argument("item_id")
        sp.add_argument("--actor", default="james")
        if name == "approve-request":
            sp.add_argument("--evidence", required=True)
        if name == "accept":
            sp.add_argument("--evidence", required=True)
        if name == "block":
            sp.add_argument("--cause", required=True)

    args = p.parse_args(argv)
    ledger = Ledger(args.db, owner_token=os.environ.get("ONE_OWNER_TOKEN"))
    try:
        if args.cmd == "create":
            item = ledger.create_item(args.title, args.actor, args.key)
            print(_show(ledger, item))
        elif args.cmd == "list":
            items = ledger.list_items()
            print("\n".join(_show(ledger, i) for i in items) or "(no work items)")
        elif args.cmd == "show":
            print(_show(ledger, ledger.get_item(args.item_id)))
        elif args.cmd == "claim":
            print(_show(ledger, ledger.claim(args.item_id, args.actor)))
        elif args.cmd == "approve-request":
            print(_show(ledger, ledger.transition(
                args.item_id, State.NEEDS_OWNER_APPROVAL, args.actor,
                evidence_ref=args.evidence)))
        elif args.cmd == "accept":
            print(_show(ledger, ledger.transition(
                args.item_id, State.DONE, args.actor,
                evidence_ref=args.evidence,
                owner_token=os.environ.get("ONE_OWNER_TOKEN"))))
        elif args.cmd == "block":
            print(_show(ledger, ledger.transition(
                args.item_id, State.BLOCKED, args.actor, detail=args.cause)))
        elif args.cmd == "cancel":
            print(_show(ledger, ledger.transition(
                args.item_id, State.CANCELLED, args.actor)))
    except LedgerError as e:
        print(f"refused: {e}", file=sys.stderr)
        return 1
    finally:
        ledger.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
