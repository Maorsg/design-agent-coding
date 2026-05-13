---
name: decompose
description: Break a system or subsystem into the next level down. Use when the user wants to start a new design, or expand an existing component into smaller pieces. Top-down only.
---

# decompose — top-down breakdown

Splits a parent (system or component) into 3-7 children at the next layer down.

## Steps

1. **Identify the parent.** If decomposing the system, parent is `system`. Otherwise, ask which component.
2. **Restate what the parent does.** Use the responsibility from the schema, or ask the user if it's missing.
3. **Propose children.** Suggest 3-7 named children with one-line responsibilities each. Bias toward:
   - Each child owning a distinct slice of responsibility (no overlap).
   - Names that describe what they do, not how (`order-validator` not `order-utils`).
   - Stop when a child is small enough to spec as a handful of functions.
4. **Workshop with the user.** Default mode is `workshop`. Iterate until the user is happy with the shape.
5. **Route through `deliberate`.** Each new component is a separate write. Batch them into one deliberation since they're proposed together.
6. **Suggest next move.** After writing, point at the `define-component` step for the most central child, or `define-interface` if interactions between siblings are obvious.

## Heuristics

- If the user proposes a child that overlaps with another, surface it: "this looks like it overlaps with X — do they merge, or what's the boundary?"
- If a child needs to know about more than 3 siblings, the decomposition might be wrong. Flag it.
- Never decompose past the function level. Functions are leaves.
