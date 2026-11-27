# ADK RAG PostgreSQL Harness

A code memory on PostgreSQL and `pgvector`, built from open source parts. It
keeps a repository indexed incrementally and searches it by meaning and by text.

The plan is in the course backlog (`docs/tasks/code-memory-postgres.md`). Phases 1
to 7 are done: the Postgres core, incremental sync, search, syntax-aware chunks, symbols,
imports, memory, the MCP server, the ADK wiring, the evaluation and the course.

## Quick View: How it Works

**[Open the interactive flow](https://claude.ai/artifact/GRLxiHpRE9oML4ngJAyvnb)**, or [its file in this repository](../flowcharts/2026-10-30-code-memory-postgres-jev/code-memory-postgres-jev.html).
It shows, in Portuguese, how one question travels with Jev in `adk web` and without
it through MCP or the CLI.

[![The code memory flow](../flowcharts/2026-10-30-code-memory-postgres-jev/code-memory-postgres-jev.visual-check.1440x900.light.png)](https://claude.ai/artifact/GRLxiHpRE9oML4ngJAyvnb)

## Start

```bash
uv sync --extra postgres
docker compose up -d postgres
ollama pull qwen3-embedding:4b
```

The default connection is
`postgresql://harness:harness@localhost:5433/harness_rag`. Copy `.env.example`
to `.env` and export it to change a setting.

## Work in isolated worktrees

Keep the main checkout for integration. Give each feature or agent its own
worktree and branch:

```bash
git fetch origin
git worktree add ../wt-<feature-id> -b feature/<id> origin/main
cd ../wt-<feature-id>
uv sync --extra postgres
```

Each worktree owns its dependencies, caches, builds, index path and database
project. Never copy a real `.env*` file into a worktree. Use a synthetic
database and explicit test configuration for local services. The environment,
`.venv`, Docker Compose project name, ports and volumes must be unique to the
worktree or test identifier; never reuse a running service from another
worktree.

For a fixed service or evaluation, pin the checkout to a known SHA:

```bash
git worktree add --detach ../wt-service <known-sha>
cd ../wt-service
uv sync --extra postgres
docker compose -p harness-test-<id> up -d postgres
```

The service and database must read this pinned worktree. They must not follow
the agent's other worktree while it receives updates. The index is tied to the
repository folder and revision used during indexing; re-run ingestion for a
new revision instead of silently mixing files from two worktrees.

Integrate in a detached worktree and validate the merged tip before publishing:

```bash
git fetch origin
git worktree add --detach ../wt-integrate origin/main
git -C ../wt-integrate merge --no-ff feature/<id>
cd ../wt-integrate
uv sync --extra postgres
docker compose -p harness-integrate-<id> up -d postgres
uv run --with pytest pytest
git push origin HEAD:refs/heads/main
```

This standalone distribution uses `main` as its integration branch. When the
harness is installed in a consumer repository, replace `origin/main` and
`refs/heads/main` with that repository's integration ref, such as `develop`.

Use `git worktree list` to inspect worktrees, `git worktree remove <path>` to
remove a finished one and `git worktree prune` to clean stale administrative
records. Remove orphaned worktrees without `--force`; reserve `--force` for
temporary local CI worktrees. The same branch cannot be checked out in two
worktrees. If a branch, remote or indexed revision diverges, stop and ask the
repository owner.

Agents must not run `reset --hard`, force pushes, `checkout -B`, `switch -C`,
`branch -f/-D`, `worktree add -B`, `clean -f`, `stash drop/clear`, rebase or
amend of a published commit.

Enable the repository-level push guard once per checkout:

```bash
git config core.hooksPath .githooks
```

Use `./scripts/git-safe <command> ...` for Git commands that can change state.
The `pre-push` hook blocks ref deletion and non-fast-forward updates even when
the wrapper is bypassed. The guard is provider-neutral and does not replace
the repository owner's normal review and authorization process.

## Index and search

From the repository root, with the local RAG package available:

```bash
uv run python -m adk_rag_postgres_harness.cli index /path/to/repo --project my-repo
uv run python -m adk_rag_postgres_harness.cli search "where is the login handled" --project my-repo
```

Use `--collection code` or `docs` to narrow a search, and `--json` to get the
text of each result. To go from a name to its definition and its importers:

```bash
uv run python -m adk_rag_postgres_harness.cli symbol useUser --project my-repo
uv run python -m adk_rag_postgres_harness.cli uses useUser --project my-repo
uv run python -m adk_rag_postgres_harness.cli uses src/contexts/user/useUser.tsx --project my-repo
```

`tests/test_sync.py` needs the container running and creates
a temporary database for each test; without the container it is skipped.

## Memory

```bash
uv run python -m adk_rag_postgres_harness.cli remember "Retries live in the API client." \
  --project my-repo --kind decision --source "PR 12"
uv run python -m adk_rag_postgres_harness.cli recall "where do retries live" --project my-repo
```

`remember` writes to `docs/harness/memories.jsonl` in the target repository
(`HARNESS_MEMORY_FILE` changes the path) and to the database. **Commit that file:**
Git is the backup, and `index` makes the database match it. On a new machine, clone
the repository and run `index`; a branch switch works the same way. A damaged line,
such as a merge conflict, stops `index` and is never overwritten. To merge parallel
branches without conflicts, add `docs/harness/memories.jsonl merge=union` to the
repository's `.gitattributes`.

- **Credentials:** `remember` refuses text or sources that look like a credential,
  without repeating the value, and `index` stops on one edited into the file. The
  check uses patterns, so it reduces the risk but does not replace reviewing the file
  in the diff.
- **Replacing a decision:** `--supersedes <id>` keeps the old memory in the file and
  hides it from `recall`, unless you pass `--include-superseded`. A memory is replaced
  only once, and repeating a replaced text is refused instead of bringing it back.
- **Editing by hand:** `index` validates the file and applies the edits. An invalid
  line stops it with the line number.
- **Feature logs:** `recall` also searches `docs/harness/session-handoff.md` and each
  feature's `progress.md` and `handoff.md`. They are already versioned and indexed,
  so they are not copied into the memory file.
- **Without Ollama:** the memory is saved and matches by text, and the next `index`
  embeds it.

## MCP server

The server gives an agent the same functions as the CLI, without Google ADK:
`search_code`, `find_symbol`, `read_lines`, `remember` and `recall`.

### One server per project

One database holds every project. Each table is scoped by project, and the
`embeddings` table is a cache by content and model, so identical text in two
projects is embedded once. What separates projects is the server: each one serves
exactly one project, the `--project` name given to `index`. Register one server in
each repository, all pointing to the same database. The server refuses to start
when its project is not in the database, and lists the projects it does hold, so a
wrong name shows in the agent's client instead of on the first search.

Run `claude mcp add` in the root of each target repository. The `local` scope keeps
the entry out of Git and ties it to that folder, so every repository can use the
same server name `code-memory`. Replace `$HARNESS` with the absolute path of this
folder. The three projects below share the default database:

```bash
CLI="uv run --directory $HARNESS --extra postgres python -m adk_rag_postgres_harness.cli"

cd ~/code/shop-web
$CLI index ~/code/shop-web --project shop-web
claude mcp add --scope local code-memory -- $CLI mcp --project shop-web

cd ~/code/payments-api
$CLI index ~/code/payments-api --project payments-api
claude mcp add --scope local code-memory -- $CLI mcp --project payments-api

cd ~/code/mobile-app
$CLI index ~/code/mobile-app --project mobile-app
claude mcp add --scope local code-memory -- $CLI mcp --project mobile-app
```

Use another database only to keep one organization's code apart from another's,
for example your own projects in `harness_rag` and a company's projects in a
database of their own that can be backed up or handed over alone. Create it once,
then pass the same `--database-url` to `migrate`, `index` and every `mcp`
registration of that organization:

```bash
psql postgresql://harness:harness@localhost:5433/harness_rag -c 'CREATE DATABASE acme'
ACME=postgresql://harness:harness@localhost:5433/acme
$CLI migrate --database-url "$ACME"
$CLI index ~/work/acme-api --project acme-api --database-url "$ACME"
claude mcp add --scope local code-memory -- $CLI mcp --project acme-api --database-url "$ACME"
```

Check each registration from its repository with `claude mcp get code-memory`. It must
show this folder's current path: after moving the harness, register every repository
again, because a server whose `--directory` no longer exists does not start.

Keep `HARNESS_EMBED_PROVIDER` and `HARNESS_EMBED_MODEL` equal to the ones used by
`index`. When a project was indexed with other values, pass them to that server with
`claude mcp add -e HARNESS_EMBED_MODEL=... code-memory -- ...`.

`agy mcp add` and `codex mcp add` take the same command, but their settings apply to
every repository. Give each project its own server name there, such as
`code-memory-shop-web`, so one project's server is never used in another repository.
In headless agy, allow the tools for the session with `--settings`, such as
`mcp(code-memory-shop-web/search_code)`. Claude Code and agy have been tested;
`codex mcp add` has not.

- **Always loaded:** the tools set `anthropic/alwaysLoad`. Otherwise Claude Code hides
  them behind its tool search, and the agent uses grep without ever seeing them.
- **Reading files:** `read_lines` serves indexed files only, up to 400 lines per call,
  and neither it nor the search follows a link. See what stays out of the index below.
- **Failures:** the tools return an error that says what to do. Without Ollama,
  `search_code` and `recall` fail, while `remember`, `find_symbol` and `read_lines`
  keep working.
- **Freshness:** the server does not reindex. Until you run `index` again, new files
  are not found, and `stale` marks files that changed.
- **Worktrees:** the server reads the folder that was indexed, not the agent's
  worktree.

## With Jev in ADK

The same index serves `adk web`, where Jev decides whether to search, which collection
to use (`code`, `docs` or `memory`) and which strategy (`hybrid`, `semantic` or
`keyword`). This path only reads: `remember` stays in the CLI and MCP.

```bash
cd ../adk-rag-harness
uv sync --extra adk --extra openrouter --extra postgres
HARNESS_RAG_PROVIDER=postgres HARNESS_RAG_PROJECT=my-repo uv run adk web
```

- **Cost:** Jev and the conversation model are billed through OpenRouter by default.
  The search itself stays local.
- **Failures:** with the database or the embedding model down, a retrieval ends in
  `blocked` with `human_review`, and so does a search with no evidence. `keyword` needs
  no model, so it still works without Ollama. A missing or unknown project stops the
  app when it starts.
- **Embedding model:** keep the same `HARNESS_EMBED_PROVIDER` and `HARNESS_EMBED_MODEL`
  used by `index`, because other vectors do not exist in the database.
- **`memory`:** it always searches by meaning and by text, whatever strategy was chosen.

## What gets recorded

Searches from the CLI, MCP and `adk web` are saved in the local database, to build
evaluation questions from real use: the question, the tool, the collection, the
strategy, the files returned and the time taken. Nothing leaves your machine.

```bash
uv run python -m adk_rag_postgres_harness.cli queries --project my-repo
uv run python -m adk_rag_postgres_harness.cli queries --project my-repo --json > queries.json
```

A question that looks like a credential is saved masked, using the same patterns as
`remember`. Questions Jev answers without searching are not recorded. The log is lost
with the database, so export it first. `HARNESS_QUERY_LOG=off` turns it off.

## How it works

- **Discovery:** files come from Git and `.ragignore`, as in `rag-harness`.
- **Left out:** symbolic links, names that start with `.env` or contain `secret` or
  `credential`, binary and unreadable files, files over 512 KB and lines over 5,000
  bytes. `index` lists each one with its reason, and they do not stop the others. The
  name check also leaves out code such as `useCredentials.ts`.
- **Moving a project:** `index` refuses a missing folder, and a folder other than the
  one the project was indexed from unless you pass `--move`.
- **Syntax-aware chunks:** tree-sitter splits TS, TSX and JS into components,
  hooks, functions, classes and types, with their leading comments. Definitions
  over 80 lines split between statements; short neighbors stay together. Python
  keeps its AST chunks, and other files keep line chunks.
- **Symbols and imports:** definitions and imports are stored per file. Imports
  resolve to indexed files through relative paths and the `tsconfig.json` aliases.
- **Incremental sync:** a file is chunked again only when its hash or the chunker
  version changes. Chunks are saved before embedding, so an interrupted run resumes on the next one.
- **Embedding cache:** `embeddings` is keyed by content hash and model. Identical
  text is embedded once, vectors of several models coexist, and returning to a
  model recomputes nothing.
- **Searching one collection:** reciprocal rank fusion over the top 50 from HNSW and the top
  50 from full text. Identifiers are split, so `login` finds `handleLogin`.
- **Searching everything:** without a collection, the search goes by meaning only. On the
  Biometrik questions, full text pulled long documents above the code: 56% at hit@5
  against 91% (`evals/`).
- **Names in code style:** `useUser` or `get_user` return their definition first.
- **Results:** the database gives the path and lines, and the text is read from
  disk. `stale` marks a file that changed after indexing, because its lines may
  have moved.

## Embedding model

The default is `qwen3-embedding:4b` on Ollama: local, free and open. The column
holds 1,024 dimensions, because a pgvector HNSW index accepts at most 2,000, so
longer vectors are cut and normalized again. A model with fewer dimensions, such
as `nomic-embed-text` (768), fails with a clear error instead of being padded.

Vectors from different models cannot be converted. To change models, set
`HARNESS_EMBED_MODEL` and run `index` again: only the embeddings are computed.

## Keeping the existing vectors valid

A vector stays valid while the same text produces the same chunk hash, and the
model id and query text stay the same. `tests/test_reference_hashes.py` pins them
for the files in `tests/fixtures/reference/`: chunk hashes for code and docs,
`search_text`, the text sent to the model for a query, the model id, the vector
size, the migration names and the Compose project name. When one of these tests
fails, the change needs a planned reindex of every database.

Two read-only checks run against real indexes. Neither writes nor calls a model:

```bash
# Rebuild the chunks of every unchanged file and compare them with the database.
uv run --extra postgres python -m adk_rag_postgres_harness.cli verify-index --project my-repo
# Rows per table and digests of the index, for every harness database on the server.
uv run --extra postgres python scripts/fingerprint.py --out ~/harness-backups/fingerprint.json
uv run --extra postgres python scripts/fingerprint.py --compare ~/harness-backups/fingerprint.json
```

`verify-index` skips files that changed on disk since indexing and exits with 1
when a chunk differs. `--compare` exits with 1 when a digest or a row count
differs; the `queries` table grows with use and is not compared. Keep the
fingerprint out of the repository: it lists the folders of the indexed projects.
