---
id: TASK-61
title: >-
  Reject collisions between the compliance branch and the default branch before
  any write
status: Done
assignee:
  - '@claude'
created_date: '2026-12-12T12:42:35Z'
updated_date: '2026-12-12T12:43:04Z'
labels: []
dependencies: []
references:
  - src/github_manager/engine.py
  - tests/test_engine.py
  - README.md
modified_files:
  - src/github_manager/engine.py
  - tests/test_engine.py
  - README.md
priority: medium
type: bug
ordinal: 59000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
The engine force-resets and deletes the configured `branch` and its derived `<branch>-staging` branch. If either name equals the default branch of a managed repository, `fix` would force-update or delete that default branch, because the pull request is synchronized before rulesets are applied. Config loading cannot catch this: the default branch differs per repository and is only known once the repository is listed. Source: finding J-001 of the project review of 2026-12-12.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A repository whose default branch equals the configured branch gets an error result naming the collision, in check and in fix
- [x] #2 A repository whose default branch equals the derived staging branch gets an error result naming the collision, in check and in fix
- [x] #3 On a collision no ref changes and no write is made, both with pending file changes and with an obsolete open pull request
- [x] #4 Another repository with distinct branch names is still processed in the same run
- [x] #5 README documents the collision error
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Add failing tests in tests/test_engine.py for both collisions (pending changes, obsolete pull request, check mode) and for an unaffected second repository.
2. Add a collision guard in process_repo after the profile is resolved and before _evaluate; derive the staging name in one helper shared with _rebuild_branch.
3. Document the error in README.
4. Run task dev:format && task verify.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
`process_repo` now compares the default branch of the repository with the configured branch and its `-staging` branch before reading or writing anything. On a collision the repository gets an error result naming the collision, in `check` and in `fix`; other repositories are processed as before. The staging name is derived in one helper shared with `_rebuild_branch`.

Verification: 8 new parametrized cases in tests/test_engine.py (both collisions, pending changes and obsolete pull request, check and fix) failed before the change and pass after it; `task dev:format && task verify` exits 0.

Trade-off: rule findings of a colliding repository are not shown until the branch name is corrected.
<!-- SECTION:FINAL_SUMMARY:END -->
