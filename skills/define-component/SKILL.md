---
name: define-component
description: Flesh out a single component - responsibility, what it owns, what it depends on, what it exposes. Use when a component exists but is thin, or when the user wants to deep-dive on one part of the system.
---

# define-component

Specs one component fully.

## Fields to fill

- `responsibility`: one sentence. "Validates incoming orders against inventory and pricing rules."
- `owns`: data or state this component is the source of truth for.
- `depends_on`: other component IDs it calls.
- `exposes`: interface IDs other components use to call it.

## Steps

1. Confirm which component. If the user names one not in the schema, propose creating it via `decompose` first.
2. Show current state via `express` mode `focus`.
3. Ask one question at a time, in this order: responsibility → owns → depends_on → exposes. Skip fields already filled unless the user wants to revise.
4. For each `depends_on` or `exposes`, check the referenced ID exists. If not, ask whether to create it or rename.
5. Route the change through `deliberate`. Default mode `standard`.

## After

Suggest defining at least one function for this component via `define-function`, or defining an interface via `define-interface`.
