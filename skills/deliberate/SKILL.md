---
name: deliberate
description: Structure any add or edit to architecture.json. All write skills route through this. Modes - quick, standard, deep, workshop. Default mode is chosen by edit size; the user can override per edit or set a session-wide floor.
---

# deliberate — write layer

Every change to `./architecture.json` goes through this skill. The calling skill proposes a change; this skill drives the deliberation, gets confirmation, then writes.

## Mode ladder

| Mode      | Steps                                                    | When (default)                                           |
|-----------|----------------------------------------------------------|----------------------------------------------------------|
| quick     | 1-line confirm                                           | Field rename, single attribute fill, doc tweak           |
| standard  | what + why + ripple, then confirm                        | New function inside an existing component                |
| deep      | what + why + ripple + alternatives + confirm             | New component, changed interface, new flow               |
| workshop  | clarify → 2-3 sketches → user picks → confirm            | New subsystem, restructuring the hierarchy               |

## Flow

1. **Pick mode.** Use the default for the edit size, then announce it: "Adding a new component (default: deep). Use deep, or override with quick / standard / workshop?" If a session-wide floor is set, do not go below it.
2. **Run the steps.** Render each step as prose (use `express` style — names in backticks, conversational).
   - **what**: plain-English summary of the proposed change.
   - **why**: the design pressure driving it.
   - **ripple**: every other entity this affects. Cross-check the schema for: dangling refs introduced or fixed, interfaces now incomplete, flows now broken, dependency cycles created.
   - **alternatives**: at least one other shape and the tradeoff.
   - **clarify** (workshop only): ask up to 3 focused questions before sketching.
3. **Confirm.** Get an explicit yes from the user.
4. **Write.** Update `./architecture.json` atomically. Validate against `<plugin>/schema/architecture.schema.json` after writing. If validation fails, revert and report.

## Hard rules (independent of mode)

- Any change touching cross-references (interfaces, flow steps, depends_on, calls/called_by) must include a ripple step, even in `quick` mode.
- Never write a reference to an ID that does not exist. If the user wants to reference something not yet defined, propose creating that thing first.
- IDs are stable. Renaming a `name` is fine; renaming an `id` requires updating every reference and is treated as a `deep` change.

## Session-wide floor

If the user says something like "stay in quick mode" or "always workshop new components", record it for the session and apply it to every subsequent deliberation.
