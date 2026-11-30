# Frontend architecture

> Direction for new UI flows. Existing components stay as they are until a
> planned feature changes them. Adapt the layer names and paths to the
> project's framework; keep the dependency direction.

## Layers and dependencies

```text
Pages / layouts -> Feature UI -> Application (hooks, use cases) -> Domain
                       |                    |
                       v                    v
                shared components     Infrastructure (HTTP, storage, browser APIs)
```

- **Pages / layouts** compose routes, metadata and providers. They know nothing
  about persistence.
- **Feature UI** holds the components, screen states and user events of one
  feature. It depends on presentation contracts, not on direct HTTP calls.
- **Application** coordinates actions through hooks or use cases, maps DTOs and
  owns loading and error states.
- **Domain** holds types, pure rules and transformations, independent of the UI
  framework.
- **Infrastructure** implements HTTP clients, storage and browser integrations.

## Incremental convention

New flows go in `src/features/<feature>/` with `ui/`, `application/`,
`domain/` and `infrastructure/`. Reusable components without business rules
stay in a shared components folder. Global state is used only when more than
one feature needs it.

## Boundary rules

- Client code never reads secrets or variables that are not public by design.
- HTTP requests live in adapters or hooks and return typed contracts; do not
  scatter fetch calls and payload mapping across the component tree.
- Reusable validation rules belong to the domain or application layer, not to
  one visual handler.
- [project-specific rule, e.g. server components by default, client
  components only when state, effects or browser APIs are needed]
