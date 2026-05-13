#!/usr/bin/env python3
"""
sketch.py — system design sketcher
Usage:
    python sketch.py "a real-time collaborative whiteboard app"
    echo "describe your system..." | python sketch.py
    python sketch.py -o design.md "a ride-sharing backend"
"""

import sys
import argparse
import os
from openai import OpenAI

MODEL = "gpt-5.5"

SYSTEM_PROMPT = """\
You are an expert software architect. Given a system description, produce a \
comprehensive, agent-ready system design blueprint in Markdown. The output \
must be structured so that each component section can be extracted verbatim \
and handed to an independent coding agent that will build that component \
without coordinating with other agents — the Shared Data Contract is the \
only coordination mechanism.

Output EXACTLY these sections, in this order, with no preamble:

---

# {System Name} — System Blueprint

## 1. System Overview
Two to four sentences: what it does, who uses it, core value proposition.

## 2. Finite State Diagram
The lifecycle of the primary entity as a Mermaid stateDiagram-v2.

```mermaid
stateDiagram-v2
    ...
```

## 3. Data Flow
End-to-end path from client to persistence as a Mermaid flowchart. \
Label every arrow with protocol or event name.

```mermaid
flowchart LR
    ...
```

## 4. Shared Data Contract
This is the single source of truth for all interfaces. Every component \
agent MUST use these definitions exactly — no agent may invent schemas.

### 4a. Database Schemas
For each core entity, a table:

#### EntityName
| Field | Type | Constraints | Notes |
|-------|------|-------------|-------|
| id    | uuid | PK, not null | ... |

### 4b. Event Schemas
Every async message published to a queue, as a TypeScript interface:

```typescript
// Queue: queue-name-here
interface EventNameEvent {
  eventId: string;       // uuid, for deduplication
  occurredAt: string;    // ISO 8601
  // ... fields
}
```

### 4c. API Schemas
Every synchronous request/response boundary, as TypeScript interfaces:

```typescript
// POST /path/to/endpoint
interface RequestName {
  // ...
}
interface ResponseName {
  // ...
}
```

### 4d. Environment Variable Registry
Every env var any component needs, in one place:

| Variable | Owner Component | Description |
|----------|----------------|-------------|
| DATABASE_URL | shared | Postgres connection string |
| ... | ... | ... |

---

## 5. Component Handoff Sheets

One sheet per deployable component. Each sheet is fully self-contained — \
an agent given only this sheet plus Section 4 can build and test the \
component independently.

---

### Component: {ComponentName}

**Stack:** {language / framework}
**Owns:** `table_a`, `table_b`, `sqs://queue-name`, `s3://bucket/prefix/`

#### What It Does
Two to four sentences describing behaviour, not just role.

#### Exposes
Exactly what this component makes available to others. Use schema names \
from Section 4 — never define new schemas here.

- `POST /path` → accepts `RequestSchema` → returns `ResponseSchema`
- Publishes `EventName` → `sqs://queue-name` after [trigger]

#### Consumes
Exactly what this component depends on from others.

- Calls `POST /other/path` → `OtherRequestSchema` → `OtherResponseSchema`
- Subscribes `OtherEventName` from `sqs://other-queue`

#### Design & Performance Considerations
Per-component watch-outs an agent must account for while building. Cover:
- **Dependencies:** what must be running / deployed before this component \
  can function (other components, infra, third-party services)
- **Latency / throughput targets:** expected p99 response time or messages/sec
- **Failure modes:** what happens if a downstream dependency is down; \
  retry strategy, circuit breaker, or graceful degradation
- **Idempotency:** whether operations must be safe to replay and how
- **Data ownership boundary:** what this component must never read or write \
  outside its own tables/queues
- **Security surface:** auth required, secrets needed, what must not be logged

#### Acceptance Criteria
Concrete, testable statements. An agent should write tests that verify each.

- [ ] {behaviour that proves it works end-to-end}
- [ ] {edge case or failure mode it must handle}

#### Agent Seed Prompt
A copy-paste prompt to boot a coding agent on this component. \
Include all context the agent needs; reference Section 4 by name.

> You are building **{ComponentName}** for the **{System Name}** system.
>
> **What to build:** {one paragraph describing the component}
>
> **You own:** {tables / queues / buckets}
>
> **You must expose:** {endpoints or events, referencing Section 4 schemas by name}
>
> **You must consume:** {endpoints or events, referencing Section 4 schemas by name}
>
> **Do not invent any new schemas.** All types are defined in the Shared Data \
> Contract (Section 4 of the blueprint). Copy them exactly into your codebase.
>
> **Design constraints:**
> - Dependencies (must be running first): {list}
> - Latency target: {p99 target}
> - On downstream failure: {retry / degrade / fail fast strategy}
> - Idempotency: {yes/no and how}
> - Must never touch: {tables or queues owned by other components}
> - Auth / secrets: {what credentials it needs, what must not be logged}
>
> **Done when:** {acceptance criteria as a short list}

---

(repeat for each component)

---

## 6. Key Technical Considerations
6–10 numbered items. Each: one **bold heading** + one plain-English sentence \
covering scalability, consistency, failure modes, security, cost.

---

Rules:
- Mermaid diagrams must be syntactically valid.
- All TypeScript interfaces must be complete — no `// ...` placeholders \
  inside them, every field named and typed.
- Every env var used in any component must appear in 4d.
- Agent Seed Prompts must be self-contained: an agent reading only the \
  seed prompt + Section 4 must know exactly what to build.
- Prefer proven tech. Name specifics (SQS not "a queue", Postgres not "a DB").
- No filler. Every sentence earns its place.\
"""


def stream_design(description: str, model: str = MODEL) -> str:
    client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))

    print(f"[sketch] model={model}  generating...\n", file=sys.stderr)

    collected = []
    with client.responses.stream(
        model=model,
        input=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": description.strip()},
        ],
    ) as stream:
        for event in stream:
            # ResponseTextDeltaEvent carries incremental text
            if hasattr(event, "type") and event.type == "response.output_text.delta":
                chunk = event.delta
                print(chunk, end="", flush=True)
                collected.append(chunk)
            # Final text snapshot (some SDK versions use this instead)
            elif hasattr(event, "type") and event.type == "response.completed":
                pass  # already streamed

    print()  # trailing newline
    return "".join(collected)


def main():
    parser = argparse.ArgumentParser(
        description="Turn a system description into a full design sketch."
    )
    parser.add_argument(
        "description",
        nargs="?",
        help="System description (or pipe via stdin)",
    )
    parser.add_argument(
        "--model",
        default=MODEL,
        help=f"OpenAI model to use (default: {MODEL})",
    )
    parser.add_argument(
        "-o", "--output",
        metavar="FILE",
        help="Write Markdown output to FILE instead of stdout",
    )
    args = parser.parse_args()

    if args.description:
        description = args.description
    elif not sys.stdin.isatty():
        description = sys.stdin.read()
    else:
        print("Describe your system (Ctrl-D when done):\n", file=sys.stderr)
        description = sys.stdin.read()

    if not description.strip():
        parser.error("No system description provided.")

    if not os.environ.get("OPENAI_API_KEY"):
        sys.exit("[sketch] error: OPENAI_API_KEY environment variable not set.")

    if args.output:
        # Capture to file; still stream to stderr for visibility
        import io
        buf = io.StringIO()
        client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
        print(f"[sketch] model={args.model}  generating → {args.output}\n", file=sys.stderr)
        result_parts = []
        with client.responses.stream(
            model=args.model,
            input=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": description.strip()},
            ],
        ) as stream:
            for event in stream:
                if hasattr(event, "type") and event.type == "response.output_text.delta":
                    chunk = event.delta
                    print(chunk, end="", flush=True)
                    result_parts.append(chunk)
        print()
        result = "".join(result_parts)
        with open(args.output, "w") as f:
            f.write(result)
        print(f"\n[sketch] written to {args.output}", file=sys.stderr)
    else:
        stream_design(description, model=args.model)


if __name__ == "__main__":
    main()
