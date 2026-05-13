---
name: review
description: Consistency-check the architecture - orphan refs, undefined IDs, cycles, components with no consumers, functions not in any flow. Use when the design feels done, or when the user wants a sanity pass.
---

# review

Reads `./architecture.json` and reports issues. Does not write directly — proposes fixes via `deliberate`.

## Checks

1. **Dangling references.** Every ID in `depends_on`, `exposes`, `calls`, `called_by`, `from`, `to`, `function` (in flow steps) refers to an existing entity.
2. **Mutual references.** If A's `depends_on` includes B, B's `exposes` should include the interface from A.
3. **Cycles.** Build the dependency graph from `depends_on`. Report any cycle. Cycles are not always wrong, but they should be intentional.
4. **Orphan components.** Components with no `called_by` from any function and no flow step referencing them.
5. **Orphan functions.** Functions that appear in no flow.
6. **Empty fields.** Components with no responsibility. Functions with no behavior. Interfaces with no payload.
7. **Top-down violations.** Functions whose `component` doesn't exist. Components whose `parent` (if set) doesn't exist.

## Output

Use `express` style. Group findings by severity:
- **Broken** — dangling refs, missing required fields, top-down violations. Must fix.
- **Suspect** — cycles, orphans, empty payloads. Worth a look.
- **Thin** — fields that exist but feel underspecified. Optional.

For each finding, propose a concrete fix and offer to route through `deliberate`.
