# system-design plugin

A Claude Code plugin for top-down architecture design. Conversations produce a structured `architecture.json` describing components, functions, interfaces, and flows.

## What it gives you

- A conversational design process, top-down: system → subsystems → components → functions.
- A single source of truth: `./architecture.json` per project, validated against a JSON schema.
- A read layer (`express`) that turns the JSON into prose so you never have to look at it.
- A write layer (`deliberate`) that thinks before mutating — with modes scaled to edit size, user-overridable.

## Skills

| Skill              | What it does                                                     |
|--------------------|------------------------------------------------------------------|
| `system-design`    | Parent — drives the conversation, picks the next move            |
| `express`          | Renders any slice of the schema as prose                         |
| `deliberate`       | Wraps every write with a quick / standard / deep / workshop think|
| `decompose`        | Breaks a system or component into 3-7 children                   |
| `define-component` | Specs one component                                              |
| `define-function`  | Specs one function                                               |
| `define-interface` | Specs the contract between two components                        |
| `trace-flow`       | Walks a user action end-to-end                                   |
| `review`           | Consistency-checks the design                                    |

## Use

In any directory, ask Claude to design a system: "let's design a URL shortener".
- The parent skill picks up automatically.
- It creates `./architecture.json` if missing.
- You drive the conversation; the design fills in.

## Files

- `./architecture.json` — the design itself, in your project directory.
- `<plugin>/schema/architecture.schema.json` — the JSON schema.
