# ADR-003: Public Readiness — Hide Internal Development Trail, Keep Governance Skeleton

- **Status**: Proposed
- **Date**: 2026-05-05
- **Supersedes**: ADR-002's artefact-visibility clause (other clauses of ADR-002 — License / Deliverables — remain in effect; ADR-002 itself is removed from the public tree but kept in git history)
- **Context**: TASK_public_ready_scrub. output-guard is being lifted from a "0→1 first-cut showcase" to a genuinely public-facing tool. ADR-002 originally chose to leave the development-process artefacts (`memory/`, `archive/`, `AGENTS.md`, `.opencode/`) tracked as a "live showcase". We now reverse that decision: the casual visitor should encounter a clean Python library, not a live development log.

## Decision

### 1 · Hide the runtime development trail

The following paths are removed from the public tree (`git rm --cached` + `.gitignore` · history is preserved · no `git filter-repo`):

- `memory/SESSION_LOG.md` · `memory/INDEX.md` · `memory/EVERGREEN.md`
- the seven memory slices: `memory/{design,dev,test,bugs,prompts,integrations,code_recon}.md`
- `memory/config/harness-version.yaml` (the file name itself reveals the methodology)
- `memory/ephemeral/` · `memory/tasks/`
- `archive/` (TASK archives + session tape)
- `.opencode/` (runtime config + plugin)
- `AGENTS.md` (the project-wide execution protocol · ~673 lines · sanitising it would cost more than hiding it)
- `docs/design/ADR-002-open-source-readiness.md` (superseded by this ADR)

Local working directories keep these files; only the remote view is cleaned.

### 2 · Keep the governance skeleton visible

The following files stay tracked, with their **comments sanitised** (no methodology version numbers, gap ids, spec section references, methodology vocabulary):

- `memory/config/role-map.yaml` — task state → role mapping
- `memory/config/invariants.yaml` — governance check list
- `memory/config/session_retention.yaml` — log retention window
- `memory/roles/analyst.slice.md` · `memory/roles/builder.slice.md` · `memory/roles/reviewer.slice.md` — role definitions

Business fields are untouched: `states`, `allowed_write`, `forbidden`, `task_terminal_states`, `session_protocol_writes`, `check` bash scripts, schema, the role execution-step lists, anti-pattern lists, and the `INV-X` ids themselves all stay intact. Only the comments lose their methodology cross-references.

### 3 · Polish the README to a "production-ready tool" voice

- The differentiation table moves immediately after the pitch (skim readers should see *production governance gate ≠ benchmarking suite* in three seconds).
- The "Planned API · not yet runnable" caveat is removed (Rule / Judge / Golden / config loader / CLI all landed; 108 tests green).
- §Project Structure is rewritten and stops referencing `memory/` and `.opencode/`.
- A new `examples/` directory holds three zero-LLM-cost teaching scripts (rule-only, rule + mocked judge, golden regression).

### 4 · Bilingual README hard rule stays

`README.md` and `README.zh-CN.md` must change in the same round (recorded under memory/dev.md 2026-05-05).

## Public visibility boundary

This ADR is the explicit place where we draw the line between "what the public sees" and "what stays internal".

**Visible to the public**:

- Project structure (`src/` · `tests/` · `demo/` · `examples/` · `docs/design/`)
- The six governance skeleton files listed above (with sanitised comments)
- ADR-001 (technical architecture decisions) and this ADR-003 (public readiness)
- Standard OSS files (`README.md` · `README.zh-CN.md` · `LICENSE` · `CONTRIBUTING.md` · `CODE_OF_CONDUCT.md` · `pyproject.toml` · `.gitignore`)
- The library source under `src/output_guard/`, its tests, demo, and examples

**Not visible to the public**:

- Specific methodology references (spec section numbers · gap ids · methodology version strings · playbook section indices · invariant-to-version mappings — `INV-X` ids stay, version suffixes go)
- The full runtime protocol (`AGENTS.md`)
- Session history (`memory/SESSION_LOG.md` · `archive/sessions/`)
- TASK archives (`archive/<date>/TASK_*`)
- The seven memory slices (`memory/{design,dev,test,bugs,prompts,integrations,code_recon}.md` and `EVERGREEN.md`)
- Runtime configuration (`.opencode/`)

**Why draw the line here**:

Keeping the governance skeleton visible signals the engineering rigour any serious OSS project should embody — there are explicit roles, an explicit set of invariants, ADR-driven decisions. That signal is independent of any specific methodology. Hiding the spec-section / gap-id / version vocabulary prevents the casual reader from reverse-engineering the methodology back to its source while it is still in active iteration. When the methodology stabilises and is open-sourced separately, this ADR can be revisited and the references restored.

## Consequences

- Public readers see a clean library with visible governance signals, not a live development trail.
- Local development continues against the same repo (everything hidden is `.gitignore`d, not deleted from disk).
- The methodology source remains free to iterate without dragging output-guard's public surface along.
- Future TASKs no longer need to consider "should this leak into the public tree" — `.gitignore` and the role-map handle it.

## Explicitly Deferred (carried over from the TASK scope fence)

- No PyPI publish workflow
- No GitHub Actions CI
- No new business features in this TASK · no edits to the three evaluation layers (`src/output_guard/{core,layers,golden,config}`)
- No engine performance work
- No i18n beyond English + Simplified Chinese
- No edits to ADR-001's main body (only the three sketch drifts on L58 / L75 / L82)
