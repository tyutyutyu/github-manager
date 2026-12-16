---
id: TASK-69
title: Evaluate the workflow files once per ruleset decision
status: Done
assignee: []
created_date: '2026-12-12T21:30:15Z'
updated_date: '2026-12-16T00:49:04Z'
labels: []
dependencies:
  - TASK-63
references:
  - src/github_manager/rules/workflows.py
  - src/github_manager/rules/ruleset.py
  - src/github_manager/engine.py
  - tests/test_engine.py
priority: low
type: enhancement
ordinal: 67000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
One evaluation of a `repo_ruleset` rule parses the same workflow files several times:
- `RepoRuleset.apply` (`src/github_manager/rules/ruleset.py`) scans for trusted callers through `workflow_check_problem` and again through `_caller_checks`;
- `_verify_required` (`src/github_manager/engine.py`) asks `requires_workflow_check` again when the auto-merge is decided.

File reads are cached by the workspace; the YAML parsing in `_compose` (`src/github_manager/rules/workflows.py`) is not.

Measured on 2026-12-12 with the fakes: one `repo_ruleset` rule with `reusable_workflow_checks`, a pending file change, `auto_merge = true`, `fix` mode.

| Workflow files | Parses | CPU time in YAML parsing |
| --- | --- | --- |
| 1 trusted caller | 3 | 2 ms |
| 10 trusted callers | 30 | 22 ms |
| 100 trusted callers | 300 | 249 ms |
| 1 plain `verify` | 5 | 1 ms |

The saving is therefore small per repository, and network time probably dominates a run. The benefit for a real run is not proven.

Source: finding J-009 of the project review of 2026-12-12.

## Objective
The workflow decision of a `repo_ruleset` rule is computed once per repository evaluation and reused for the auto-merge decision, provided that a measurement shows that this is worth the extra state.

## Scope
### In scope
- A measurement on a real read-only run before any code change.
- One decision per applicable rule and evaluation that holds the trusted caller checks, the result of the plain check and the reason when it does not qualify.

### Out of scope
- Any change of findings, messages, ruleset payloads or merge decisions.
- Caching parsed documents across repositories or for `self_hosted_runners` and `default_branch_push_only`.

## Implementation plan
1. Measure: run `task repos:check` (read-only) with a temporary timer around `_compose` and compare the CPU time of the repeated parses with the total run time. Do not commit the timer. Record the numbers in the implementation notes. If the repeated parses take less than 5% of the run time, stop, report the numbers to the owner and propose to archive this task instead of adding the state.
2. Otherwise add a test in `tests/test_engine.py` that counts the `_compose` calls with `monkeypatch` for 1 and 10 trusted callers and for a plain `verify`, and that fails with today's counts.
3. Compute the decision once, after the writes of the other rules, and give the same decision to `apply` and to the auto-merge decision. Do not keep it on the rule instance or in a module global: rule instances are shared by every repository of the run. It must not live longer than the `_Evaluation` of the repository.
4. Keep both guards of the auto-merge decision: no manual finding of the rule, and the ruleset write succeeded.

## Verification
- `uv run pytest tests/test_engine.py tests/test_rules_ruleset.py -q --no-cov` — the new counting tests fail before the change and pass after it; every existing test passes unchanged.
- Repeat the measurement of step 1 and the table above, and record before and after in the final summary.
- `task dev:format && task verify` — every project gate passes (exit code 0).

## Dependencies and risks
- Depends on the task that cancels a pending auto-merge: it changes the same eligibility code in `engine.py`, and it fixes a defect, so it goes first.
- Risk: a stale decision could allow a merge that is no longer guarded. The scope limit in step 3 prevents it.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The share of repeated workflow parsing in a real read-only run is measured and recorded before any code change
- [ ] #2 With trusted callers only, each workflow file is parsed once for the ruleset and auto-merge decisions of one evaluation, for 1, 10 and 100 files
- [ ] #3 With a plain verify job and no trusted caller, each workflow file is parsed at most twice: once for the caller scan and once for the plain check
- [x] #4 Findings, ruleset payloads and auto-merge results are unchanged: the existing tests pass without modification
- [ ] #5 The decision of one repository is never used for another repository or another run, shown by a test with two repositories and one shared rule instance
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Every acceptance criterion is satisfied and covered by the named tests
- [x] #2 task dev:format && task verify exits 0
- [x] #3 The final diff contains no unrelated changes, temporary files or secrets
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-69-evaluate-the-workflow-files-once-per-ruleset-dec.

Measurement (plan step 1, 2026-12-16, before any code change): read-only `check` of 49 repositories through the CLI, with a temporary timer around `_compose` in a wrapper script outside the repository (not committed, removed).
- Run time: 241.42 s wall, 9.16 s process CPU.
- `_compose`: 547 calls, 2.90 s CPU in total; 342 calls, 1.86 s inside `RepoRuleset.apply`.
- Repeated parses inside `RepoRuleset.apply`: 117 calls, 0.62 s CPU = 0.26% of the run time (6.8% of process CPU).
- `check` does not decide auto-merge. Upper bound for `fix`, assuming one more full decision in every repository: 2.49 s = 1.03% of the run time.
Result: below the 5% threshold, so no code was changed. The plan proposes to archive the task.

Owner decision (2026-12-16): archive the task. The repeated parses are below the 5% threshold, so acceptance criteria #2-#5 are not implemented.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Closed by the task's own stop condition (plan step 1); no code was changed.

Measurement (2026-12-16, read-only `check` of 49 repositories): repeated workflow parses inside `RepoRuleset.apply` took 0.62 s CPU of 241.42 s run time (0.26%); upper bound for `fix` with one more full decision per repository: 1.03%. Both are below the 5% threshold.

Owner decision (2026-12-16): do not add the cached decision state; archive the task. Acceptance criteria #2, #3 and #5 and DoD #1 are intentionally not implemented. AC #4 holds because no source or test changed.

Verification: `task dev:format && task verify` exits 0.

Follow-up: none. Revisit only if a later measurement exceeds 5%.
<!-- SECTION:FINAL_SUMMARY:END -->
