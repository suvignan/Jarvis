# Phase 2 AI Hardening

This document captures the stabilization pass for Jarvis phase 2. The goal of this phase is not to add new AI capabilities. It is to make the orchestration layer safer, clearer, and easier to operate before real-time voice streaming gets layered on top.

## Why this phase exists

Working code is not the same as production-safe code. AI backends tend to accumulate technical debt quickly because inference, streaming, health checks, and observability all touch the same runtime path. If those concerns are not separated early, the system becomes harder to debug and harder to extend.

This hardening pass reduces that risk by keeping each layer narrow:

* Routes validate requests only.
* Assistant service coordinates voice flow only.
* AI orchestrator owns request lifecycle and prompt flow.
* Provider layer talks to Ollama only.
* Parser layer normalizes payloads only.
* Streaming layer handles chunk lifecycle only.
* Context layer keeps short-lived conversation state only.

## What was hardened

* The legacy direct Ollama client was removed from the active path.
* AI settings were centralized into typed models for model, timeout, retry, streaming, context, and health behavior.
* Startup now runs an AI health probe that checks provider reachability, model availability, warmup behavior, and inference sanity.
* Streaming is cancellation-aware and uses explicit cleanup so partial streams do not leak control flow.
* Observability hooks now correlate AI requests with request IDs and stage timing.
* Starter unittest coverage was added for the provider, parser, orchestrator, context manager, and streaming path.

## Why cancellation safety matters

Streaming code is easy to get wrong. A client can disconnect mid-response, the request scope can be cancelled, or the consumer can stop reading early. If the provider keeps pushing chunks after that point, you can end up with noisy logs, leaked background work, or broken cleanup paths.

The current design keeps the async boundary narrow so cancellation can propagate cleanly from the caller to the stream handler and then down to the provider worker.

## Operational notes

* Keep Ollama health checks lightweight.
* Keep stream diagnostics at debug level unless you are diagnosing a problem.
* Do not add long-term memory, agent loops, RAG, or distributed infrastructure in this phase.
* Use the orchestrator as the only inference entry point.

## Phase 3 direction

The next phase should focus on real-time voice orchestration and end-to-end streaming behavior, not new AI feature breadth. The hardening work here is meant to make that next step safer.
