---
name: trace-flow
description: Walk a user-facing action through every component and function it touches end-to-end. Use to validate the design is complete and to surface missing pieces fast.
---

# trace-flow

Builds one flow as an ordered sequence of function calls.

## Steps

1. Ask for the trigger: a one-sentence user action ("user submits an order").
2. Walk it step by step. At each step:
   - Name the function that runs. If it doesn't exist, ask whether to define it now (route to `define-function`) or stub it.
   - Name the next function it calls.
3. Continue until the flow reaches a terminal state (response to user, write committed, message published).
4. Summarize the flow as prose using `express` mode `flow`.
5. Route the flow object through `deliberate`. Default mode `standard`.

## What to surface mid-trace

- A step that requires an interface that isn't defined → pause, route to `define-interface`.
- A step that crosses 3+ components → ask if there's a missing orchestrator.
- A step where the failure mode is unclear → ask "what happens if this fails?" and record as an error mode on the function.

## After

Suggest `review` to consistency-check, or another flow if the system has multiple entry points.
