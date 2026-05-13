---
name: cursor-sdk
description: Help the user build scripts, CI pipelines, or automations using the Cursor TypeScript SDK (@cursor/sdk). Use when the user wants to run Cursor agents programmatically — fire-and-forget scripts, multi-turn agents, parallel component builds, or GitHub Actions. Source of truth for Agent.create, Agent.prompt, Agent.resume, streaming, error handling, and CURSOR_API_KEY auth.
---

# Cursor SDK

The Cursor TypeScript SDK (`@cursor/sdk`) runs Cursor agents programmatically against local files or cloud-hosted repos.

Docs: https://cursor.com/docs/api/sdk/typescript

## The Three Invocation Patterns

Pick one. Don't mix them.

### 1. `Agent.prompt(...)` — one-shot

```typescript
import { Agent } from "@cursor/sdk";

const result = await Agent.prompt("Refactor src/utils.ts for readability", {
  apiKey: process.env.CURSOR_API_KEY!,
  model: { id: "composer-2" },
  local: { cwd: process.cwd() },
});
console.log(result.status, result.result);
```

Use for fire-and-forget scripts, CI steps. Disposes automatically — no cleanup needed.

### 2. `Agent.create(...)` + `agent.send(...)` — durable with follow-ups

```typescript
import { Agent } from "@cursor/sdk";

const agent = Agent.create({
  apiKey: process.env.CURSOR_API_KEY!,
  model: { id: "composer-2" },
  local: { cwd: process.cwd() },
});

try {
  const run = await agent.send("Find the bug in src/auth.ts");
  for await (const event of run.stream()) {
    if (event.type === "assistant") {
      for (const block of event.message.content) {
        if (block.type === "text") process.stdout.write(block.text);
      }
    }
  }
  const result = await run.wait();

  const run2 = await agent.send("Now write a regression test for it");
  await run2.wait();
} finally {
  await agent[Symbol.asyncDispose]();
}
```

Use when you need streaming, multi-turn conversation, or lifecycle control (cancel, status).

### 3. `Agent.resume(...)` — continue an existing agent

```typescript
const agent = Agent.resume(previousAgentId, {
  apiKey: process.env.CURSOR_API_KEY!,
  model: { id: "composer-2" },
  local: { cwd: process.cwd() },
});
const run = await agent.send("Also update the changelog");
await run.wait();
```

Use across process boundaries — crons, webhooks, interactive CLIs. Re-pass `mcpServers` on resume; they aren't persisted.

## Running Multiple Agents in Parallel

```typescript
import { Agent } from "@cursor/sdk";

const apiKey = process.env.CURSOR_API_KEY!;
const base = "/Users/you/project";

await Promise.all([
  Agent.prompt("Build the meal-api service", { apiKey, model: { id: "composer-2" }, local: { cwd: `${base}/meal-api` } }),
  Agent.prompt("Build the receipt-worker service", { apiKey, model: { id: "composer-2" }, local: { cwd: `${base}/receipt-worker` } }),
  Agent.prompt("Build the notification service", { apiKey, model: { id: "composer-2" }, local: { cwd: `${base}/notification` } }),
]);
```

Each agent gets its own `cwd` — they run concurrently and independently.

## Auth

```bash
export CURSOR_API_KEY="cursor_..."
```

Get keys at https://cursor.com/dashboard/cloud-agents. The SDK reads `CURSOR_API_KEY` automatically; pass `apiKey` explicitly in shared/service code.

## Local vs Cloud

- **Local** — agent runs on your machine, uses your environment and credentials. Pass `local: { cwd }`.
- **Cloud** — agent runs on a Cursor-hosted VM against a cloned repo. Pass `cloud: { repos: [{ url, branch }] }`. Supports `autoCreatePR: true`. Omitting both silently defaults to local.

## Error Handling

Two distinct failure modes — handle them separately:

```typescript
import { Agent, CursorAgentError } from "@cursor/sdk";

try {
  const run = await agent.send(prompt);
  const result = await run.wait();
  if (result.status === "error") {
    // Agent ran but failed mid-run. Check transcript and tool outputs.
    process.exit(2);
  }
} catch (err) {
  if (err instanceof CursorAgentError) {
    // Never started — auth, config, network. Check err.isRetryable.
    process.exit(1);
  }
  throw err;
}
```

## Top Five Traps

1. **No `local`/`cloud` → silently local.** Always pass runtime explicitly.
2. **Skipping `wait()`** leaks internal watchers and hides terminal status. Always call it.
3. **Forgetting `[Symbol.asyncDispose]()`** leaks child processes. Always in a `finally`, or use `Agent.prompt()`.
4. **Not guarding `run.supports(...)`** before `cancel()` or `conversation()` — not all runtimes support all ops.
5. **Blind retries on non-retryable errors** can create duplicate cloud runs. Check `err.isRetryable`.

## Production Checklist

- `try/finally` with `[Symbol.asyncDispose]()` on every `Agent.create/resume`
- Log `run.id` and `agent.agentId` right after `send()` — you'll need them if the stream hangs
- Exit 0 = finished, exit 1 = startup failure (`CursorAgentError`), exit 2 = run failure
- Set `skipReviewerRequest: true` for unattended cloud CI runs
- Pass `apiKey` explicitly in shared infrastructure code

## Model Selection

```typescript
import { Cursor } from "@cursor/sdk";
const models = await Cursor.models.list({ apiKey: process.env.CURSOR_API_KEY! });
```

Default: `composer-2`. Use `{ id: "auto" }` to let the server pick. Model is required for local, optional for cloud.
