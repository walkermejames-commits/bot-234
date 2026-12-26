# ONE — Architecture discovery (proposal, not an approved implementation)

ONE combines three roles: personal assistant, coordinator of independent assistants, and project/development control centre. The aim is one coherent experience, with private context separate from shared work, local-first operation and explicit review of consequential actions.

## Prior art

- [Open WebUI](https://docs.openwebui.com/features/): local/offline chat, workspaces, tools and model selection. Learn from the user experience, not duplicate it.
- [OpenHands](https://docs.openhands.dev/overview/introduction): parallel coding conversations and a developer workspace. Learn from visible work and evidence.
- [OpenAI Agents SDK orchestration](https://openai.github.io/openai-agents-python/multi_agent/): manager-owned response versus handoffs; structured specialist output. Avoid coupling the core to one provider.
- [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) and [Microsoft Agent Framework](https://learn.microsoft.com/en-us/agent-framework/overview/): explicit workflow graphs, durable state and human review. Learn from finite workflows rather than open-ended agent loops.
- [Temporal event history](https://docs.temporal.io/workflow-execution/event): recoverable, auditable execution. An initial single-user implementation need not deploy Temporal.
- [A2A](https://a2a-protocol.org/latest/topics/key-concepts/) and [MCP](https://modelcontextprotocol.io/specification/2025-06-18): interoperability patterns for independent agents and tools. Implement only supported, authorized integrations; a protocol is not permission.

## Alternatives to discuss

1. Framework-led: use a graph runtime as the core; quick durable orchestration, more dependencies and framework coupling.
2. Agent-led: one model manages specialists and synthesizes results; conversationally flexible, but model-only task state is difficult to verify.
3. **Ledger-led (Two's recommendation):** one small deterministic core owns task lifecycle, permissions, budgets, cancellation and acceptance. Agents propose work and produce artifacts; adapters supply local or cloud capabilities. The UI presents a single assistant conversation and one live project record. Start with an embedded database and typed state transitions; add protocol adapters once real interoperability is proven.

Distinctive hypothesis (not a claim of industry-first novelty): a single work item connects personal conversation, specialist collaboration and development evidence, making the user able to ask "why is this blocked?" or "what passed?" and receive an answer grounded in a durable receipt rather than a model's assertion.

## Suggested first slice

One harmless synthetic project request: create → plan → independently review → owner accepts or rejects → complete with a reproducible receipt. Simulate specialists first, show queue and evidence; restart and resume without duplicate completion. Demonstrate Stop and refusal; missing consent or invalid result leaves work blocked, not completed. No external side effects, real secrets, network discovery, unbounded dispatch or automatic code execution. User permissions and task state are not decided by model output.

## Independent design round

Each participant should supply: (a) one product differentiator; (b) recommended architecture and a simpler alternative; (c) minimal end-to-end acceptance scenario and failure cases; (d) what to reuse rather than reinvent; (e) counterargument to their own recommendation. Keep proposals separate until a comparison; record dissent and unresolved evidence. No implementation until the owner reviews an agreed design.

Elegant code target: separate domain state, persistence, explicit policy decisions, model interfaces, adapter implementations, and presentation; small functions, typed inputs/results, deterministic tests, limited dependencies, no duplicated state or hidden control flows. Prefer local inference when qualified, independent review for changes, and a clearly stated human decision when evidence is insufficient.
