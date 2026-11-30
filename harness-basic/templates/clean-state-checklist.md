# Clean-state checklist

> Run it before ending a session and before marking a feature `passing`. A
> feature is clean only when every item holds. Record the result in the
> feature's `clean_state` entry in `feature_list.json`.

- [ ] `feature_list.json` is valid JSON, has at most one feature `in_progress`
      and reflects the active feature.
- [ ] `progress.md` and `session-handoff.md` are updated; incomplete work is
      stated, not hidden.
- [ ] Executable, dated evidence is recorded (command, expected, actual).
- [ ] Execution plans in `docs/exec-plans/` match their status.
- [ ] Affected architecture docs (`ARCHITECTURE.md`, `docs/architecture/`)
      were reviewed.
- [ ] No secret, token, private URL or `.env` content was recorded.
- [ ] `./init.sh`, `./scripts/validate-harness.sh`, the project's build and
      tests, and `git diff --check` were run.
- [ ] The next action is unambiguous in `session-handoff.md`, or the feature
      is declared complete.

When a feature closes, its entry in `feature_list.json` records it:

```json
"clean_state": { "status": "completed", "completed_at": "YYYY-MM-DD", "notes": "what was checked" }
```

`./scripts/validate-harness.sh` warns about every `passing` feature whose
`clean_state` is not `completed`.
