---
id: TASK-62
title: Keep the required workflow check when the workflow files cannot be listed
status: Done
assignee:
  - '@claude'
created_date: '2026-12-12T20:43:02Z'
updated_date: '2026-12-12T20:48:10Z'
labels: []
dependencies: []
references:
  - src/github_manager/rules/ruleset.py
  - tests/test_rules_ruleset.py
  - tests/test_engine.py
  - README.md
modified_files:
  - src/github_manager/rules/ruleset.py
  - tests/test_rules_ruleset.py
  - tests/test_engine.py
  - README.md
priority: high
type: bug
ordinal: 60000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
When the file tree of a repository is unavailable (404) or truncated, `repo_ruleset` treats the repository as if no workflow ran the required check and rewrites the managed ruleset without it. One failed listing thus removes a working merge protection from every open pull request, although no workflow changed. "Cannot be known" must be told apart from "there is none". Source: finding J-002 of the project review of 2026-12-12.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 With an unlistable tree, a plain required workflow check already in the managed ruleset is not removed
- [x] #2 With an unlistable tree, a trusted caller check (`<check> / <job>`) already in the managed ruleset is not removed
- [x] #3 With an unlistable tree, other differences of the managed ruleset are still fixed, and checks that no longer come from the config or the workflows are still removed
- [x] #4 A manual finding says that the check is kept because the workflow files cannot be listed, and auto-merge is not enabled in that run
- [x] #5 With an unlistable tree and no such check in a managed ruleset, the result is unchanged: the check is not added and the manual finding says so
- [x] #6 With a listable tree a check without a matching workflow is still removed, also in the run after the listing recovers
- [x] #7 README documents the exception
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Add failing tests: rule level in tests/test_rules_ruleset.py (plain, caller, stale check, no existing check), engine level in tests/test_engine.py (no write, manual finding, recovery, auto-merge).
2. In RepoRuleset, when original_paths(WORKFLOWS_DIR) is None, read the managed ruleset and keep its checks that the rule itself could have derived from a workflow; word the manual finding accordingly.
3. Document the exception in README.
4. Run task dev:format && task verify.
<!-- SECTION:PLAN:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
When the workflow files cannot be listed, `RepoRuleset.apply` now keeps the workflow checks that the managed ruleset already requires (the plain `required_workflow_check` or a configured caller's `<check> / <job>`) and reports `required check ... is kept: ...` as a manual finding. The rest of the ruleset is still synchronized and any other stale check is still removed. With a listable tree, or without such a check in the managed ruleset, the result is unchanged. Auto-merge stays off in such a run because of the manual finding.

Verification: 7 of the new test cases in tests/test_rules_ruleset.py and tests/test_engine.py failed before the change; all pass after it. `task dev:format && task verify` exits 0 (886 passed, 1 skipped: the live sandbox test is not configured).

Limit: if the tree of a repository can never be listed, the finding is permanent and a check that is no longer needed must be removed by hand (documented in README).
<!-- SECTION:FINAL_SUMMARY:END -->
