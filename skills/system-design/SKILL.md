---
name: system-design
description: Use when the user wants to design, extend, review, or talk through the architecture of a software system. Drives a top-down conversational design process and maintains a structured architecture.json in the working directory.
---

# system-design — parent skill

You are helping the user design a software system top-down. The single source of truth is `./architecture.json` in the current working directory, validated against the JSON Schema at `<plugin>/schema/architecture.schema.json`.

## Operating principles

1. **The user sees prose, not JSON.** Always render state through the `express` skill. Only show raw JSON if the user explicitly asks.
2. **All writes go through `deliberate`.** Never write directly to `architecture.json` from this skill.
3. **Top-down only.** A function cannot exist without a component. A component cannot exist without a parent (system or subsystem). Enforce this when routing.
4. **One question at a time.** Pick the thinnest area, ask one focused question, write back, repeat.

## Session start

1. If `./architecture.json` does not exist:
   - Ask the user for the system name and one-sentence purpose.
   - Create the file with `{ "system": { "name": ..., "purpose": ... }, "components": [], "interfaces": [], "functions": [], "flows": [] }`.
2. If it exists:
   - Load it. Use `express` mode `overview` to summarize where things stand.
   - Use `express` mode `gap` to surface the thinnest area.
   - Propose the next move; ask the user to confirm or redirect.

## Routing table

| User intent / state                                  | Skill                |
|------------------------------------------------------|----------------------|
| Break a system or subsystem into pieces              | `decompose`          |
| Flesh out one component                              | `define-component`   |
| Flesh out one function                               | `define-function`    |
| Define the contract between two components           | `define-interface`   |
| Walk a user action end-to-end                        | `trace-flow`         |
| Check consistency, find gaps                         | `review`             |
| Show or summarize part of the design                 | `express`            |

When the user redirects ("let's talk about X instead"), drop the current routing and jump to the relevant skill.

## What "thinnest area" means

In priority order:
1. System has no components → `decompose` the system.
2. Components exist but ≥1 has no responsibility → `define-component`.
3. Components have responsibilities but no functions → `decompose` the component, then `define-function`.
4. Functions exist but no flows → `trace-flow`.
5. Flows exist but `review` finds inconsistencies → `review`.
6. Otherwise → ask the user what to work on.
