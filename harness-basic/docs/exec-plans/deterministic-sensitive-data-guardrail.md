# Planned Feature: Deterministic Sensitive-Data & Synthetic-Only Guardrail (Skill + Python/JS Libs + Pre-Commit Gate)

> **Status:** `planned` (queued — pending repository architecture map & reorganization with `archify` before implementation).
> **Origin:** Cross-tracked with `youtube_automation` backlog (`deterministic-sensitive-data-guardrail-skill-and-libs`).
> **Target Layer:** `harness-basic/` (installable upstream core inherited by `adk-rag-postgres-harness`, `area-copilot`, and external repositories).

## 1. Problem Statement
Markdown/prompt-only guardrails are probabilistic: LLMs occasionally hallucinate or bypass text instructions and stage real credentials, personal PII, unencrypted dumps, or unsafe network commands. Protection must be enforced **deterministically in code** at the Git/CLI boundary.

## 2. Planned Deliverables (Post-Reorganization)
1. **Guardrail Skill + Automatic `init.sh` Verification**:
   - Author `sensitive-data-guardrail/SKILL.md` (defining the strict sensitive-data ban and *synthetic-only* fixture policy).
   - Update `harness-basic/templates/init.sh` to automatically surface/verify the skill and confirm the deterministic pre-commit hook is installed and active.
2. **Single Declarative Pattern Catalog + Dual-Runtime Libs (Python & JS/TS)**:
   - Shared rules file (e.g., `sensitive_patterns.json`) designed for continuous incremental enrichment.
   - Zero-dependency **Python** (`scripts/sensitive-data-guard.py`) and **JavaScript/Node** (`scripts/sensitive-data-guard.mjs`) validators consuming the exact same catalog with cross-runtime parity tests:
     - **Secrets & credentials (regex + entropy)**: API keys (OpenAI, Anthropic, Gemini, AWS, GitHub, Stripe, Supabase `service_role`, JWTs), connection strings with passwords, PEM/SSH private keys, `.env*` files, and unencrypted SQL dumps (non-`.age`).
     - **Synthetic-only enforcement**: block real personal emails/phones/IDs in fixtures, tests, and docs; allow only explicitly synthetic formats (RFC 2606 `@example.com` / `@test.local`, `SYNTHETIC_TEST_*`, `is_synthetic=true`).
     - **Network / exfiltration command checks**: flag dangerous network commands (`curl`, `wget`, `nc`, `scp`, `rsync`, env-var exfiltration) in scripts, staged diffs, or command wrappers.
3. **Mechanical Pre-Commit Enforcement**:
   - Add `scripts/gate-sensitive-data.sh` wired into `harness-basic/.githooks/pre-commit` (fail-closed on `git diff --cached` and staged filenames) alongside `gatekeeper.sh` and `e2e-gate.sh`.
   - Structural test suite `harness-basic/tests/test_sensitive_data_guard.sh` proving blocked sensitive fixtures and allowed synthetic fixtures.

## 3. Prerequisite Before Implementation
1. Generate a clear visual architecture map of `ai-systems-engineering-harnesses` using the **`archify`** skill to review boundaries across `harness-basic`, `area-copilot`, `adk-rag-postgres-harness`, and the other packages.
2. Confirm final placement of the skill bundle (core `harness-basic` vs. shared skills profile) and then implement v1 upstream so all derived harnesses inherit it cleanly.
