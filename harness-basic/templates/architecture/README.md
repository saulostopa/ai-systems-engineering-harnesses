# Reference architecture

`ARCHITECTURE.md`, at the repository root, describes the system as it is.
These documents set the direction for new code, one per side:

- [frontend.md](frontend.md): UI layers, dependencies and boundary rules.
- [backend.md](backend.md): server layers, dependencies and boundary rules.

They do not claim a migration that has not happened. Existing code moves to
this shape only when a planned feature touches it.

Record decisions that change these documents as ADRs in this folder
(`adr-001-<topic>.md`, `adr-002-<topic>.md`, ...).
