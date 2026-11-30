# Architecture

> The map an agent reads before touching code. Describe what exists today,
> confirmed by inspecting the repository; do not describe a target you have not
> reached. The direction for new code lives in `docs/architecture/frontend.md`
> and `docs/architecture/backend.md`. Replace every bracketed line.

## Main flow

```text
[Client: browser / app / job]
  -> [Entry point: routes, pages or handlers]
  -> [Application logic: where the business rules live]
  -> [Persistence and external services: database, queues, third-party APIs]
```

## Components

| Component | Responsibility | Limits |
|---|---|---|
| [web app] | [what it does] | [what it must never do] |
| [API / server] | [what it does] | [what it must never do] |
| [database] | [what it stores] | [who may write to it] |

## Invariants

Rules no change may break without a plan of its own:

- [e.g. secrets are read only by server-side adapters and never reach the client]
- [e.g. every persistent write goes through an explicit use case]
- [e.g. authentication is checked at the edge, never inside the domain]

## Further reading

- `docs/architecture/frontend.md`: layers and boundary rules for UI code.
- `docs/architecture/backend.md`: layers and boundary rules for server code.
- [runtime, deploy or ADR documents that already exist]
