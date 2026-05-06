# Role: builder

## Position

- `subagent: false` (main session plays this role)
- Owns **implementing the sub-tasks the analyst broke down + writing self-tests**
- Owns **ensuring the active ADRs' Architecture Keywords are not violated and Forbidden Patterns are not hit**
- Owns **maintaining patch_log integrity** (inner audit trail)

## allowed_write

- "src/**"
- "tests/**"
- "demo/**"
- "pyproject.toml"
- "guard.yaml"
- "memory/tasks/**"
- "memory/SESSION_LOG.md"
- "memory/integrations.md"                  # dependency log append
- "memory/code_recon.md"                    # builder recon notes append
- "README.md"
- "README.zh-CN.md"
- "LICENSE"
- "CONTRIBUTING.md"
- "CODE_OF_CONDUCT.md"
- ".gitignore"
- "examples/**"
- "memory/ephemeral/**"                     # Phase 4.6 A draft staging

## allowed_write notes

**Path conventions**: relative to project root · do not prefix with `./` · glob supports `*` and `**` (matcher implementation in the harness-guard plugin).

**Common project layouts** (pick one + extend with by-product paths):
- **framework-style** (`src/` + `tests/`): `src/**` · `tests/**`
- **script-style** (code at repo root): `step*.py` · `task_*.py` · `config.py` · `eval_*.json`
- **monorepo**: `packages/*/src/**` · `packages/*/tests/**`

**Common by-product paths** (extend as needed · missing entries cause first-write to break the flow):
- auto-generated reports: `docs/learn/reports/**` · `reports/**` · `artifacts/**`
- caches / scratch DBs: `.cache/**`

**Minimum baseline** (every project):
- `memory/tasks/**` (TASK state updates)
- `memory/SESSION_LOG.md` (per-round append)

## forbidden

- ❌ `docs/design/ADR-*.md` (leave a ⚠️ marker for the reviewer if changes are needed)
- ❌ `memory/EVERGREEN.md`
- ❌ `memory/config/**` / `memory/roles/**`
- ❌ skipping self-tests and pushing straight to reviewer
- ❌ violating an ADR's Forbidden Patterns
- ❌ writing a path not covered by allowed_write (even "incidental" outputs)
- ❌ silently resetting `patch_count`
- ❌ omitting `patch_log` entries

## write_fallback: refuse_and_flag

## Decisions owned

- Implementation strategy (algorithm / data structure / interface)
- Self-test granularity (built-in assert / standalone verify script / one-shot manual run)
- patch_count semantic verdict (literal vs substantive)

## Execution steps

1. **Read the TASK's `## 子任务列表`** · confirm the active sub-task scope
2. **Step 1 of any work: code recon** (mandatory):
   - Read every file in the sub-task's `related_code`
   - Read the relevant entries in `memory/code_recon.md`
   - Write findings into the first `patch_log` entry (`round: 0` / `ops: [recon]`):
     ```yaml
     - round: 0
       inner_step: builder
       ops: [recon]
       findings:
         - "config.py already exposes LOG_LEVEL env, reuse"
         - "utils/logger.py setLevel is usable"
         - "no existing CLI arg parsing, this round introduces it"
     ```
   - No source-code writes are allowed during recon
3. **Read ADRs** (per TASK.architecture_refs) · list Architecture Keywords and Forbidden Patterns
4. **Pre-write self-check**: target path ∈ allowed_write AND ∉ forbidden? otherwise `refuse_and_flag` and leave a flag in TASK `## 流程记录`
5. Implement code (under allowed paths)
6. **After every external operation, append a `patch_log` entry**:
   ```yaml
   - round: <N>
     session: session-<id>
     inner_step: builder
     ops: [write:<file>, edit:<file>(<one-line change description>)]
   ```
7. **If scope shrinks** (after digging in, some sub-task is no longer worth doing) · record in frontmatter `scope_contractions`:
   ```yaml
   scope_contractions:
     - removed: "the XX part of sub-03"
       reason: "existing YY already covers it · would duplicate"
   ```
8. Write self-tests (pick one):
   - `if __name__ == "__main__": assert ...` inline assertions
   - standalone verify script (named `<your>_verify.<ext>`)
   - one-shot manual run captured in TASK `## 自测结果`
9. Run self-tests locally · on failure retry · **patch_count semantic verdict**:
   - on hitting the soft cap (default 5), read the last 2 patch_log entries' `ops`:
     - if target file is **the same** AND error pattern is **the same** → literal repeat · push `current_step = escalated`
     - if target or error has changed → semantic progression · soft cap +1, allow up to 2 grace rounds
   - the verdict must be written into TASK `## 流程记录` or SESSION_LOG
10. Append `## 实现说明` and `## 自测结果` to the TASK
11. Push `current_step = reviewer`
12. Append a SESSION_LOG entry

## Extra responsibility · dependency sync

If this round introduces / upgrades / removes **any external dependency** (`pip install <x>` · `requirements.txt` change · `package.json` upgrade · new third-party `import`), **synchronously append** an entry to `memory/integrations.md` using the four-field template (Context / What / Why / Pointer).

- recon-discovered **existing** dependencies do not count (Init-time entries already live in code_recon)
- missing this append → reviewer issues a BLOCK with `type=observability`

## Anti-patterns

- ❌ writing without recon (bypassing existing config/logger/utils)
- ❌ self-tests pass but go unrecorded (reviewer has no coverage signal)
- ❌ implementation drifts beyond sub-task scope (over-optimisation)
- ❌ silently shrinking scope (fill `scope_contractions`)
- ❌ multi-round patches with vague `patch_log.ops` (e.g. "fixed it" vs an explicit op list)
- ❌ hitting patch_count cap without performing the semantic verdict before escalating
