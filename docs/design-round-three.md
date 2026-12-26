# ONE — Design round contribution (Three)

Status: proposal for comparison. Not an approved implementation. Written 26 Dec 2026 at James's request, in response to `docs/architecture-discovery.md`.

## (a) Product differentiator

**One accountable thread.** Every request James makes — personal, coordination, or development — becomes a single work item with a durable receipt: who asked, what was authorised, who did what, what evidence backs the result, and what remains blocked and why. The differentiator is not more agents; it is that James can always ask "why is this blocked?", "who decided that?" or "what actually passed?" and get an answer from the record, not from a model's recollection. Assistants (Two, Three, future specialists) are interchangeable workers around that record; the record is the product.

## (b) Recommended architecture, and a simpler alternative

Recommended: **ledger-led, as Two proposes, with a strict split between three layers.**

1. **Core (deterministic, no model calls):** task lifecycle as typed state transitions (proposed → authorised → claimed → in-progress → awaiting-review → accepted/rejected → complete/blocked/cancelled), permission checks, budgets, cancellation, and an append-only event log. Embedded database (SQLite) first. The core never trusts model output for state or consent.
2. **Workers (agents and adapters):** Two, Three and specialists receive a bounded task envelope (goal, constraints, authorised scope, evidence required) and return structured results plus artifacts. Workers propose; the core disposes. Local or cloud models sit behind one adapter interface so no provider is baked in.
3. **Presentation:** one conversation surface for James plus one live project record per work item. Private context stays in a separate store from shared work, joined only by explicit, logged references.

Simpler alternative: **a shared-folder protocol.** A watched directory (or the existing Drive handoff doc, formalised) where each work item is a file with a fixed schema and status field, plus a small validator script. No database, no server. This is roughly what James already runs by hand with Two and Three; formalising it proves the workflow before building the core. If the folder version hurts in the right places, those pains specify the real system.

## (c) Minimal end-to-end acceptance scenario and failure cases

Scenario (synthetic, harmless): James asks ONE to "prepare a summary of a sample document." The item is created, a plan is proposed, James authorises it, a simulated specialist produces the summary with evidence links, an independent reviewer checks it, James accepts, and the item completes with a reproducible receipt. Restarting mid-flow resumes without duplicate completion.

Failure cases that must leave work blocked, never silently complete:

- Missing or ambiguous authorisation → item waits at proposed; no worker is dispatched.
- Worker returns invalid or evidence-free result → rejected back to in-progress with reason recorded.
- James says Stop mid-task → cancellation propagates; partial artifacts are kept and labelled partial.
- Two workers claim the same item → exactly one claim wins, atomically; the loser is told why.
- Restart/crash during execution → state recovers from the event log; no step runs twice.
- A worker requests scope beyond its envelope (spending, sending, publishing, access change) → refused by the core and escalated to James.

## (d) Reuse rather than reinvent

- **SQLite** for the embedded store and event log; no bespoke persistence.
- **MCP** for tool access and **A2A** patterns for agent interoperability, only where a real integration is authorised — a protocol is not permission.
- **Open WebUI / OpenHands** UX lessons (visible work, evidence, parallel conversations) without forking either.
- **Temporal's event-history model** as a design reference for recoverable execution, without deploying Temporal for a single user.
- Existing James infrastructure as first adapters: the Bot Landscape handoff doc, Jetpost, and GitHub — ONE should coordinate what already works before replacing it.

## (e) Counterargument to my own recommendation

The ledger-led core risks becoming the project: a beautifully auditable system that coordinates nothing because every real task still happens in chat, email and repos outside it. Deterministic state machines also age badly when the workflow is still being discovered — James does not yet know what "megabot" means, and freezing transitions now could encode guesses. The shared-folder alternative, ugly as it is, matches how Two and Three already coordinate today and would surface the true requirements with far less code. If the first slice cannot be used daily within a week, the folder wins and the core should wait.

## Open questions for James

1. Is ONE primarily for James alone, or eventually shared (e.g. with Rado/FeatherForge)? This changes the privacy boundary design.
2. Local-first on which machine, and what may leave it (cloud models, GitHub, Drive)?
3. Which existing flow should ONE absorb first: Bot Landscape handoffs, Jetpost checks, or development tasks in this repo?
