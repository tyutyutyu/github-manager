---
id: TASK-63
title: Cancel a pending auto-merge before the verify requirement is dropped
status: To Do
assignee: []
created_date: '2026-12-12T21:29:58Z'
labels: []
dependencies: []
references:
  - src/github_manager/engine.py
  - src/github_manager/github.py
  - src/github_manager/rules/ruleset.py
  - tests/conftest.py
  - tests/test_engine.py
  - tests/test_github.py
  - README.md
priority: high
type: bug
ordinal: 61000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Auto-merge on the compliance pull request is safe only while the managed ruleset requires the `verify` check (decision-6). The engine turns it on but never turns it off, so a request made earlier can outlive the condition that justified it and GitHub may merge the pull request without `verify`.

Current behaviour (`src/github_manager/engine.py`):
- `_fix` runs `_sync_pull_request`, then the repository settings, then `_apply_ruleset`, and only then `_auto_merge`.
- `_auto_merge` returns `VERIFY_NOT_REQUIRED` when `_verify_required` is false, without looking at `pull.auto_merge`.
- With `auto_merge = false` in the configuration `_auto_merge` is not called at all.
- `GitHubApi`, `GitHub` (`src/github_manager/github.py`) and `FakeGitHub` (`tests/conftest.py`) have no call to cancel auto-merge.

Reproduced with the fakes on 2026-12-12: run `fix` with a `repo_ruleset` rule that has `required_workflow_check = "verify"` (auto-merge is enabled), then run it again with the same rule without that option and an unchanged file change. The ruleset is updated to no longer require `verify`, the report says `not enabled: verify is not required`, and the pull request is still in `fake_github.auto_merge_on`.

TASK-62 already keeps the required check when the workflow files cannot be listed; that case does not weaken the ruleset.

Source: finding J-003 of the project review of 2026-12-12.

## Objective
After a `fix` run no compliance pull request has a pending auto-merge request unless the managed ruleset still requires a `verify` check, and a ruleset is never weakened while such a request is pending.

## Scope
### In scope
"Requires a `verify` check" means that the managed ruleset, as it will be after this run, has the context `verify` or `verify / <job>` of a trusted caller.

- With `auto_merge = true`: when the open compliance pull request has auto-merge on and the ruleset will not require a `verify` check after this run, cancel the request. This also covers a requirement lost in an earlier run and repositories without rulesets.
- With `auto_merge = false`: cancel only when the ruleset change of this run removes a `verify` check that the current ruleset requires. Otherwise do not touch the request, whoever made it. This is a decision of this task, so that the flag never overrides a human choice that is still guarded by `verify`.
- The cancellation happens before the settings and the ruleset are written, and it is confirmed from GitHub's answer.
- When the cancellation fails or is not confirmed, neither the settings nor the rulesets of that repository are written, and the repository is reported as `error` with the findings kept.
- Leave the request alone when the check is kept because the files cannot be listed (TASK-62), and when several managed rulesets share the name (the run writes none of them).

### Out of scope
- The conditions under which auto-merge is enabled, the direct merge on `CLEAN`, and the no-repeat behaviour for eligible pull requests.
- Pull requests other than the compliance pull request.
- Reducing the number of workflow parses (separate task).

## Implementation plan
1. Write the failing tests first in `tests/test_engine.py`, next to the existing auto-merge tests (helpers `add_auto_merge_repo`, `run_fix`, `auto_merge_calls`). Extend `FakeGitHub` with the cancellation call, a recorded entry in `calls`, removal from `auto_merge_on`, and an injectable error like `auto_merge_error`.
2. `src/github_manager/github.py`: add a method that calls the GraphQL mutation `disablePullRequestAutoMerge(input: {pullRequestId})` next to `enable_auto_merge`. Request `pullRequest { autoMergeRequest { enabledAt } }` in the answer and raise `GitHubError` when `autoMergeRequest` is not null. The mutation, its input and the field exist in the live schema (checked 2026-12-12). Test it in `tests/test_github.py`.
3. `src/github_manager/engine.py`: add the method to the `GitHubApi` protocol. In `_fix`, between `_sync_pull_request` and `update_repo_settings`, decide whether the request must be cancelled. Use `pull.auto_merge` as read before the sync, also when the branch was rebuilt, because a rebuilt branch may still have the request. `_required_contexts` in `src/github_manager/rules/ruleset.py` reads the contexts of a ruleset or payload.
4. Let a failed cancellation propagate as `GitHubError`: `process_repo` already turns it into an `error` report that keeps the findings and diffs.
5. Show a successful cancellation in `RepoReport.auto_merge` with a text that differs from `VERIFY_NOT_REQUIRED`, also with `auto_merge = false`, so the console and the job summary show it.
6. Update the "Auto-merge" section of `README.md`: when a request is cancelled, what a failed cancellation does, and what `auto_merge = false` does not cancel.

## Verification
- `uv run pytest tests/test_engine.py tests/test_github.py -q --no-cov` — the new tests fail before the change and pass after it; the existing auto-merge tests pass unchanged.
- `task dev:format && task verify` — every project gate passes (exit code 0).

## Dependencies and risks
- Read decision-5 and decision-6 before the change (`backlog decision view decision-6 --plain`).
- Risk: with `auto_merge = true`, a request a human made on a compliance pull request without a required `verify` is cancelled. This is intended (decision-6) and must be in the README.
- Risk: the pull request can be merged between the read and the cancellation; the mutation then fails, the repository is reported as `error`, and the next run starts from the merged state.
- Do not test against the managed repositories; the live lifecycle test uses the sandbox repository only.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 When the ruleset change of a run removes the verify check and the pull request has auto-merge on, the cancellation is called before the settings and ruleset writes, and the pull request has no pending auto-merge afterwards
- [ ] #2 The same holds when the pull request branch is rebuilt in that run
- [ ] #3 With auto_merge = true, a pending request is also cancelled when the requirement was already lost in an earlier run or the repository has no rulesets
- [ ] #4 With auto_merge = false, a pending request is cancelled when this run removes the verify check, and is left alone when the check stays required or was never required
- [ ] #5 When the cancellation fails or GitHub still returns an auto-merge request, no setting or ruleset is written and the repository is reported as error with its findings and the cause
- [ ] #6 A switch from verify to verify / <job>, and a check kept because the files cannot be listed, do not cancel the request
- [ ] #7 An eligible, up-to-date pull request with auto-merge on still gets no auto-merge call
- [ ] #8 The report shows that auto-merge was cancelled, and check never cancels it
- [ ] #9 The Auto-merge section of README.md documents the cancellation, its failure and the behaviour with auto_merge = false
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Every acceptance criterion is satisfied and covered by the named tests
- [ ] #2 task dev:format && task verify exits 0
- [ ] #3 README changes named in the plan are made and match the behaviour
- [ ] #4 The final diff contains no unrelated changes, temporary files or secrets
<!-- DOD:END -->
