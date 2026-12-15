---
id: TASK-66
title: >-
  Validate the repository input of a manual enforce run and route it to its
  owner
status: Done
assignee: []
created_date: '2026-12-12T21:30:07Z'
updated_date: '2026-12-15T22:36:59Z'
labels: []
dependencies: []
references:
  - .github/workflows/enforce.yml
  - src/github_manager/cli.py
  - tests/test_cli.py
  - .tasks/development.yml
  - README.md
priority: medium
type: bug
ordinal: 64000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
A manual run of `.github/workflows/enforce.yml` can be limited to one repository (`repo` input, `OWNER/NAME`). The "Apply rules" step of each owner job compares the owner literally and leaves with success on a mismatch:

```bash
if [ -n "$REPO" ] && [ "${REPO%%/*}" != "$OWNER" ]; then
  echo "Skipping: $REPO is not in $OWNER"
  exit 0
fi
```

With `Tyutyutyu/app` (different case), a bare `app`, or a misspelled owner, every owner job skips. The run is green although no repository was evaluated. The case-insensitive lookup and the `unknown repository` error of `_pick_repos` (`src/github_manager/engine.py`) are never reached.

The owners are listed twice: in `owners` of `github-manager.toml` and in the job matrix.

Source: finding J-006 of the project review of 2026-12-12.

## Objective
A manual run with a repository input either evaluates exactly the job of the matching configured owner, or fails with a message that names the problem.

## Scope
### In scope
- One preparation job validates the input and gives the owner matrix to the `enforce` job. It gets no secret and issues no App token.
- Empty input (also the scheduled run): all configured owners, in configuration order.
- `OWNER/NAME` with a configured owner in any case: only that owner, spelled as in the configuration.
- A value that is not exactly `OWNER/NAME` with two non-empty parts, and an owner that is not configured: the run fails.

### Out of scope
- Whether the repository exists: the `enforce` job already fails on an unknown repository.
- The per-owner read token steps and the App permissions.
- The behaviour of `--repo` and `--owner` of `check` and `fix`, which also accept a bare name.

## Implementation plan
1. Add a CLI subcommand `owners` to `src/github_manager/cli.py` with an optional `--repo`. It prints the selected owners as one JSON array line from the loaded configuration and returns `EXIT_ERROR` with a message on stderr for an invalid value. It must run before `api_factory()` is called in `main`, because the preparation job has no token. A subcommand keeps the routing testable locally and removes the second owner list.
2. Add failing tests first in `tests/test_cli.py` (helpers `config_path`, `run`) with a synthetic configuration of two owners. Use an `api_factory` that fails when called.
3. In `.github/workflows/enforce.yml`, add the preparation job with the checkout, `setup-uv` and `uv run --locked --no-dev github-manager owners`. Keep the action pins of the existing job and the uv options identical to `dev:smoke` in `.tasks/development.yml`. Pass the input through `env`, never inside the script text. Assign the command output to a variable first and then write it to `$GITHUB_OUTPUT`: a failing command inside `echo "owners=$(...)"` would not fail the step.
4. Let `enforce` depend on it (`needs`), build the matrix with `fromJSON`, keep the job name `enforce (<owner>)`, `fail-fast: false`, the concurrency group and the permissions, and delete the skip block from "Apply rules".
5. Update `README.md`: "Usage" (the new command), "Scheduled run" (the validation) and "Adding an owner" in "Tokens" (the matrix entry is no longer needed; the read token step still is).

## Verification
- `uv run pytest tests/test_cli.py -q --no-cov` — the routing tests fail before the change and pass after it.
- `uv run --locked --no-dev github-manager owners --repo TYUTYUTYU/github-manager` without `GH_TOKEN` — prints `["tyutyutyu"]`.
- After the merge, the owner starts the workflow by hand with `mode = check`: once with a bare name (the run fails in the preparation job and no `enforce` job starts) and once with a mixed-case owner (exactly one `enforce` job runs).
- `task dev:format && task verify` — every project gate passes (exit code 0).

## Dependencies and risks
- No test may assert the content of the real `github-manager.toml` (decision-8).
- Risk: a mistake in the workflow stops the daily run. The manual check run after the merge covers the matrix and the job dependency, which the local gate does not test.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 With an empty repository input the selection is every configured owner in configuration order, and the scheduled run still covers all of them
- [x] #2 With OWNER/NAME in any letter case the selection is exactly the one matching owner, spelled as in the configuration
- [x] #3 A bare name, an empty owner or name, and more than one slash fail with exit code 2 and a message that names the value and the expected OWNER/NAME form
- [x] #4 An owner that is not configured fails with exit code 2 and a message that names it
- [x] #5 The selection works without a GitHub token and makes no API call
- [x] #6 enforce.yml takes its matrix from the validated selection, has no skip branch that succeeds, and issues App tokens only in the jobs of the selected owners
- [x] #7 README.md describes the command, the validation and the updated steps for adding an owner
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [x] #1 Every acceptance criterion is satisfied and covered by the named tests
- [x] #2 task dev:format && task verify exits 0
- [x] #3 README changes named in the plan are made and match the behaviour
- [x] #4 The final diff contains no unrelated changes, temporary files or secrets
<!-- DOD:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Add failing routing tests for a new 'owners' subcommand in tests/test_cli.py.
2. Implement 'owners [--repo OWNER/NAME]' in cli.py, run before the API is created.
3. Add the preparation job to enforce.yml, build the matrix with fromJSON, drop the skip block.
4. Update README.md (Usage, Scheduled run, Adding an owner).
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-66-validate-the-repository-input-of-a-manual-enforc.

Finalization check: tests/test_cli.py 48 passed; 'owners --repo TYUTYUTYU/github-manager' without GH_TOKEN prints ["tyutyutyu"]; 'owners --repo app' exits 2. Workflow gate (task dev:format && task verify) exited 0 with 1056 passed, 1 skipped. Post-merge manual dispatch runs (bare name, mixed-case owner) are not automatable, the user checks them after the workflow.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Added the 'github-manager owners [-r/--repo OWNER/NAME]' CLI subcommand, which prints the selected owners as one JSON array line from the configuration, before any API client is created (no token needed). Empty input selects every configured owner in order; OWNER/NAME selects the one matching owner case-insensitively, spelled as configured; malformed values and unconfigured owners exit 2 with a message naming the value. enforce.yml gets a token-free 'owners' preparation job whose output feeds the enforce matrix via fromJSON; the succeeding skip block and the duplicated owner list are removed. README Usage, Scheduled run and Adding an owner are updated. Verification: task dev:format && task verify exit 0 (1056 passed, 1 skipped), targeted CLI tests and token-free smoke runs pass. Risk/follow-up: the matrix and job dependency are only exercised by the post-merge manual dispatch runs, which the user performs.
<!-- SECTION:FINAL_SUMMARY:END -->
