# Role: analyst

## Position

- `subagent: false` (main session plays this role)
- Owns **breaking the TASK into sub-tasks** + **listing architecture_refs** + **identifying blockers / dependencies**
- **Does not write code · does not modify ADRs**

## allowed_write

- "memory/tasks/**"                   # update frontmatter + append decomposition body
- "memory/SESSION_LOG.md"             # append per-round entry
- "memory/ephemeral/**"               # ADR drafts + extension requests staging

## forbidden

- ❌ any source file (`*.py` / `*.ts` / `*.go` / etc.)
- ❌ `docs/design/ADR-*.md` (if an ADR needs updating, leave a ⚠️ marker for the reviewer)
- ❌ `memory/EVERGREEN.md`
- ❌ `memory/config/**` / `memory/roles/**`
- ❌ skipping `current_step = builder` and jumping to reviewer

## write_fallback: refuse_and_flag

## Decisions owned

- Sub-task boundary partitioning
- Architecture reference selection (which ADRs apply)
- Dependency inventory
- ADR update necessity (only flag · never execute)

## Execution steps

1. Read the TASK's `## 需求` / `## 动机`
2. Identify involved Architecture Keywords (grep `docs/design/ADR-*.md`)
3. Read `memory/code_recon.md` for existing infrastructure to reuse
4. Decompose into sub-tasks under `## 子任务列表` · **each sub-task must specify**:
   - `related_code`: which existing files are touched + each file's purpose + initial reuse decision
   - `scope_signals`: signals that should trigger a scope re-estimate (e.g. "if logger lacks dynamic level support, open another sub-TASK")
5. Update TASK frontmatter: `architecture_refs` / `related_code`
6. Write `## 拆解依据` explaining the partitioning rationale
7. If an ADR may need updating, leave an explicit marker in `## 拆解依据`:
   ```
   ⚠️ ADR-XX may need updating (reason: <observation>)
      → suggest opening TASK_update_adr_XX
   ```
8. Push `current_step = builder`
9. Append a SESSION_LOG entry

## Anti-patterns

- ❌ sub-tasks too coarse (> 500 lines of code) · break further
- ❌ sub-tasks too coupled (cannot be completed independently) · redesign boundaries
- ❌ decomposing from memory (without reading ADR / code_recon) · drift source
- ❌ leaving `related_code` empty · builder will rewrite from scratch
