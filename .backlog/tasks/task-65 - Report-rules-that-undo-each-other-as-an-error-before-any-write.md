---
id: TASK-65
title: Report rules that undo each other as an error before any write
status: To Do
assignee: []
created_date: '2026-12-12T21:30:04Z'
labels: []
dependencies: []
references:
  - src/github_manager/engine.py
  - src/github_manager/rules/files.py
  - tests/test_engine.py
  - tests/test_cli.py
  - README.md
priority: medium
type: bug
ordinal: 63000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Two rules can demand contents of one file that cannot both hold. The repository then stays non-compliant forever, and automation does not notice.

Confirmed with the fakes on 2026-12-12 (`fix` mode):
- Two `file_sync` rules with different ids write `x`; the repository has `b`, the templates ask for `a`, then `b`. Both rules report a fixable finding, but the last write equals the original, so `RemoteWorkspace.changes` (`src/github_manager/engine.py`) is empty. The result is `needs fix`, with no pull request and no write.
- A `file_sync` rule and a `required_lines` rule share a path and the template lacks the managed block: the same result once the repository has the template plus the block.

`main` in `src/github_manager/cli.py` counts only manual findings as unresolved in `fix` mode, so both runs exit with `0` even without `--exit-zero`. The unique id validation of the configuration cannot catch this, because the conflict depends on which rules apply to the repository.

Source: finding J-005 of the project review of 2026-12-12.

## Objective
When the file rules that apply to a repository cannot all be satisfied together, the repository is reported as `error` naming the path and the conflicting rule ids, before anything is written.

## Scope
### In scope
- Definition of a conflict: after all file rules were applied, at least one of them would still report a finding of kind `FindingKind.PULL_REQUEST` on the resulting content.
- The check runs per repository, after the profile, `only` and `exclude` filters, in `check` and in `fix`.
- The detail names the path and every rule involved: the rules that are still not satisfied and the rules that wrote that path.
- Other repositories of the run are processed as before.

### Out of scope
- Conflicts between two settings rules or two ruleset rules.
- A validation at configuration load time.
- Resolving a conflict automatically or giving rules a priority.

## Implementation plan
1. Add failing tests in `tests/test_engine.py` for the two cases above, in both rule orders, with and without an unrelated pending file change, in `check` and in `fix`. Assert that `fake_github.calls` holds only reads. Add a `tests/test_cli.py` case for the exit code with `--exit-zero`.
2. In `_evaluate`/`_apply_rules` (`src/github_manager/engine.py`), after the first pass over the rules that are not `RepoRuleset`, apply them a second time to the pending content and collect the rules that still return a `PULL_REQUEST` finding. Applying twice finds every kind of conflict, also one where a rule did not write because the repository already matched it; comparing paths in the configuration would reject valid combinations. Keep the findings of the first pass for the report.
3. The second pass must not change the reported findings, the pending changes or the settings changes, and must not add GitHub requests. `RemoteWorkspace.branch_exists` is not cached today, so either cache it or leave the rules that write no files out of the second pass.
4. Record which rule wrote which path, so the detail can name the path and the ids, sorted. Return the conflict as a `RepoReport` with `Outcome.ERROR` and the findings kept; `main` then exits with `2`, also with `--exit-zero`.
5. Document the error in `README.md`: the list of behaviours at the top (next to the branch collision entry) and the `file_sync` section.

## Verification
- `uv run pytest tests/test_engine.py tests/test_cli.py -q --no-cov` — the new tests fail before the change and pass after it.
- `task repos:check` (read-only) — no managed repository is newly reported as a conflict; if one is, it is a real conflict in `github-manager.toml`: report it to the owner and do not change the configuration in this task.
- `task dev:format && task verify` — every project gate passes (exit code 0).

## Dependencies and risks
- Risk: a rule that is not idempotent on its own output would be reported as a conflict with itself. Cover every rule type that writes files (`required_lines`, `renovate_preset`, `file_sync`, `self_hosted_runners`, `agent_files`) with a test that a single rule never conflicts.
- Risk: parsing workflow files twice adds CPU time; it adds no network time.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Two file_sync rules with different templates for one path give an error result that names the path and both rule ids, in both rule orders, in check and in fix
- [ ] #2 A file_sync rule and a required_lines rule on one path conflict when the template lacks the managed block, and do not conflict when the template contains it
- [ ] #3 A conflict is also reported when another file has a valid pending change, and nothing is written to that repository: no branch, pull request, setting or ruleset
- [ ] #4 The run exits with 2 on a conflict, also with --exit-zero, and the other repositories are still processed
- [ ] #5 Two required_lines rules with separate managed blocks in one file, and two file_sync rules limited to disjoint profiles, are not conflicts
- [ ] #6 A single rule of each file-writing type never conflicts with itself
- [ ] #7 The conflict check adds no GitHub request and leaves the findings and diffs of repositories without a conflict unchanged
- [ ] #8 README.md documents the conflict error
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Every acceptance criterion is satisfied and covered by the named tests
- [ ] #2 task dev:format && task verify exits 0
- [ ] #3 README changes named in the plan are made and match the behaviour
- [ ] #4 The final diff contains no unrelated changes, temporary files or secrets
<!-- DOD:END -->
