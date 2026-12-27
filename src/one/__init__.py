"""ONE — personal-first local coordinator core (Workstream A, Three).

Deterministic state/receipt ledger. No model calls, no network, no
credentials, no private memory. The ledger is the authority for status;
conversation is only a view of it.
"""

from .ledger import Ledger, LedgerError, State

__all__ = ["Ledger", "LedgerError", "State"]
