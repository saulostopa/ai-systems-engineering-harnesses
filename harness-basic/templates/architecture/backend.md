# Backend architecture

> Direction for new server code. It does not claim that existing code already
> follows it; migrate only what a planned feature touches. Adapt the layer
> names and paths to the project's framework; keep the dependency direction.

## Layers and dependencies

```text
HTTP / handlers -> Application (use cases) -> Domain
                       |                         ^
                       v                         |
               Infrastructure (database, e-mail, storage, external APIs)
```

- **Domain**: entities, value objects, policies and repository interfaces. It
  imports no framework, ORM, driver or external SDK.
- **Application**: use cases, DTOs and input/output ports. It orchestrates the
  business rules and depends only on the domain.
- **Infrastructure**: adapters for the database, authentication, storage,
  e-mail and third-party APIs. They implement the ports defined inside.
- **Interface / HTTP**: handlers validate the request, resolve the session,
  call one use case and translate the result into HTTP. No business rule or
  SQL lives here beyond wiring the dependencies.

## Incremental convention

New capabilities go in `src/features/<feature>/` with `domain/`,
`application/`, `infrastructure/` and `interfaces/`. Do not start a
cross-cutting refactor without an active execution plan.

## Boundary rules

- The domain never depends on environment variables, HTTP or persistence
  libraries.
- Authentication and authorization are checked in the HTTP adapter; the use
  case receives a minimal principal, not the request object.
- Every persistent write has an explicit use case, error handling and a
  migration when the database contract changes.
- Keys, database URLs and tokens are read only by infrastructure adapters and
  never return to the client.
