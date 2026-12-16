---
id: TASK-70
title: Show the required check changes of a ruleset in check --diff
status: Done
assignee: []
created_date: '2026-12-12T21:30:18Z'
updated_date: '2026-12-16T03:18:11Z'
labels: []
dependencies:
  - TASK-62
references:
  - src/github_manager/rules/ruleset.py
  - src/github_manager/engine.py
  - src/github_manager/cli.py
  - tests/test_engine.py
  - tests/test_cli.py
  - README.md
priority: low
type: feature
ordinal: 68000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
`check --diff` shows the planned file changes, but a ruleset is written directly to the repository and has no preview. `_evaluate` (`src/github_manager/engine.py`) builds `RepoReport.diffs` from file changes only, and `RepoRuleset._sync` (`src/github_manager/rules/ruleset.py`) reports just `ruleset <name> is outdated`.

This matters most in a rollout: switching from `verify` to `verify / verify` blocks the other open pull requests of the repository until the compliance pull request is merged (see *Trusted reusable workflow callers* in `README.md`). Today the operator cannot see from the preview which required checks will be added or removed.

Source: finding J-010 of the project review of 2026-12-12.

## Objective
`check --diff` shows, for every managed ruleset that `fix` would create or change, which required checks would be added and removed.

## Scope
### In scope
- Required status check contexts only, sorted, with removed and added ones told apart and the ruleset named.
- A ruleset that does not exist yet: every context is shown as added.
- A ruleset that differs only in other fields: the preview says that the required checks do not change, so the reader knows that the preview is not complete.
- A check that the rule holds back is labelled with the reason: kept because the workflow files cannot be listed (TASK-62), or not added because no workflow certainly runs it.

### Out of scope
- A diff of other ruleset fields or of repository settings: GitHub adds defaults of its own, which would make it noisy.
- The output without `--diff`, the `fix` output, the pull request body and the job summary.

## Implementation plan
1. Add failing tests in `tests/test_engine.py` with a synthetic existing ruleset (`fake_github.add_ruleset`, `CALLER_RULE`, `caller_sync`) for the switch from `verify` to `verify / verify`, and a `tests/test_cli.py` case for the printed lines with and without `--diff`.
2. Compute the two context lists where the payload is built, from the ruleset that `_sync` already fetches. `_required_contexts` reads them from a ruleset and from a payload. `RemoteWorkspace.ruleset` is not cached, so a second `workspace.ruleset(...)` call would cost another request.
3. Carry the preview from the evaluation to `RepoReport`, next to `diffs`, as immutable data, and print it in `_print_report` (`src/github_manager/cli.py`) under `show_diff` with the existing `_diff_style` colours for `+` and `-` lines. Print the text as plain `Text`, not as markup: check names come from repositories.
4. Update "Usage" and the `repo_ruleset` section of `README.md` with a short example of the switch.

## Verification
- `uv run pytest tests/test_engine.py tests/test_cli.py tests/test_rules_ruleset.py -q --no-cov` — the new tests fail before the change and pass after it.
- `task repos:check -- --diff -r tyutyutyu/github-manager` (read-only) — the preview agrees with the required checks of the repository's managed ruleset.
- `task dev:format && task verify` — every project gate passes (exit code 0).

## Dependencies and risks
- Builds on TASK-62 (done), which decides when a check is kept.
- Risk: a preview computed separately from the payload could drift from what `fix` writes. Derive it from the payload, and compare both in a test.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 For a switch from verify to verify / verify, check --diff shows verify as removed and verify / verify as added, with the name of the ruleset
- [x] #2 The added and removed checks equal the difference between the existing ruleset and the payload that the next fix run writes, shown by a test
- [x] #3 For a missing ruleset every required check is shown as added, and for a ruleset whose required checks do not change the preview says so
- [x] #4 A check that is kept or not added is labelled with the reason and is not shown as added or removed
- [x] #5 The preview makes no additional GitHub request and no write
- [x] #6 A compliant ruleset has no preview, and the output without --diff is unchanged
- [x] #7 README.md shows an example of the preview
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 Every acceptance criterion is satisfied and covered by the named tests
- [x] #2 task dev:format && task verify exits 0
- [x] #3 README changes named in the plan are made and match the behaviour
- [x] #4 The final diff contains no unrelated changes, temporary files or secrets
<!-- DOD:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-70-show-the-required-check-changes-of-a-ruleset-in.

Finalization: uv run pytest tests/test_engine.py tests/test_cli.py tests/test_rules_ruleset.py -q --no-cov: 442 passed. task verify exit 0 (1099 passed, 1 skipped, coverage 99.55%). Read-only task repos:check -- --diff -r tyutyutyu/github-manager: the repository is compliant, so no preview is printed, consistent with AC #6. The preview is computed in RepoRuleset._sync from the already fetched ruleset and the payload; the rule-conflict error path clears it because fix writes nothing there.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
check --diff now previews the required status checks of every managed ruleset that fix would create or change. RepoRuleset._sync derives an immutable RequiredCheckChanges (ruleset name, sorted removed/added contexts, held-back checks with reason) from the ruleset it already fetched and the payload it queues; it travels via RulesetChange to RepoReport.check_changes and _print_report prints it as plain Text with diff colours under --diff only. A missing ruleset lists every check as added; an unchanged check set says so; checks kept because workflow files cannot be listed or not added because no workflow certainly runs them are labelled and not counted. No extra GitHub request or write (tests count ruleset reads and writes); an engine test compares the preview with the ruleset a real fix run writes. README Usage and repo_ruleset sections document the preview with the verify -> verify / verify example. Verification: targeted tests 442 passed, task verify exit 0, live read-only check of tyutyutyu/github-manager compliant with no preview. Risk: only required checks are previewed; other ruleset field changes are only announced, by design.
<!-- SECTION:FINAL_SUMMARY:END -->
