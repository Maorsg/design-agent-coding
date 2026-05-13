---
name: define-interface
description: Specify the contract between two components - protocol, payload, sync vs async, idempotency, error semantics. Use whenever two components need to talk and the contract is not yet defined.
---

# define-interface

Specs one interface (an edge between two components).

## Fields

- `from`, `to`: component IDs. Both must exist.
- `protocol`: HTTP, gRPC, async queue, shared DB, etc.
- `sync`: true for request/response, false for fire-and-forget or pub/sub.
- `payload`: shape of what crosses the boundary.
- `errors`: named error modes the caller must handle.
- `idempotent`: whether retrying is safe.

## Steps

1. Confirm `from` and `to` exist. If not, halt and route to `decompose` / `define-component`.
2. Walk the fields. For each, surface the implications:
   - sync + non-idempotent + network → flag as a reliability hazard.
   - shared DB → flag as a coupling hazard.
   - async without an error mode → ask how the caller knows it failed.
3. Route through `deliberate`. Default mode `deep` — interfaces are load-bearing.

## After

Update `depends_on` on the `from` component and `exposes` on the `to` component if not already set. Suggest tracing a flow that uses this interface.
