---
name: define-function
description: Spec a single function - signature, inputs, outputs, behavior, side effects, callers, callees, error modes. Use when filling out the leaf level of the architecture.
---

# define-function

Specs one function on one component.

## Fields

- `component`: which component owns it (required).
- `name`: short verb-phrase. `validateCart`, not `cart_validator_function`.
- `signature`: pseudo-code one-liner. `validateCart(cartId, userId) -> ValidationResult`.
- `behavior`: one or two sentences. What it does, not how.
- `inputs`, `outputs`: shape of each.
- `side_effects`: writes, network calls, queue publishes. Empty array if pure.
- `calls`: function IDs it invokes (cross-component or same-component).
- `called_by`: function IDs or flow steps that invoke it. Often filled by `trace-flow`.
- `errors`: named error modes. `CartNotFound`, `OutOfStock`.

## Steps

1. Confirm component. If it doesn't exist, route to `decompose` or `define-component`.
2. If function ID isn't given, propose one based on the name.
3. Walk the fields above. Skip any the user has already filled.
4. For every ID in `calls`, check it exists. If not, ask whether to stub it (create with `name` only) or rename.
5. Route through `deliberate`. Default mode `standard`. If `calls` introduces a new cross-component edge, bump to `deep`.

## After

If this function is the entry point of a user action, suggest `trace-flow`. If it calls a function not yet defined, suggest defining that next.
