---
id: TASK-64
title: Match GitHub branch filter patterns when deciding the required workflow check
status: Done
assignee: []
created_date: '2026-12-12T21:30:01Z'
updated_date: '2026-12-15T21:50:51Z'
labels: []
dependencies: []
references:
  - src/github_manager/rules/workflows.py
  - tests/test_rules_ruleset.py
  - README.md
  - >-
    https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#filter-pattern-cheat-sheet
priority: high
type: bug
ordinal: 62000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
`repo_ruleset` adds the workflow check to the required checks only when a workflow certainly runs it on pull requests to the default branch. A required check that never reports blocks every merge to that branch.

`_branch_listed` in `src/github_manager/rules/workflows.py` evaluates the `branches` and `branches-ignore` filters with Python `fnmatchcase`, whose syntax differs from the GitHub Actions filter patterns. Confirmed on 2026-12-12:

| Filter | Default branch | Today | GitHub |
| --- | --- | --- | --- |
| `release/*` | `release/team/main` | matches | no match: `*` does not cross `/` |
| `mai?` | `main` | matches | no match: `?` is zero or one of the preceding character |
| `mainx?` | `main` | no match | matches |
| `v[0-9]+` | `v12` | no match | matches: `+` is one or more of the preceding character |

`_filter_problem` is the only caller of `_branch_listed`. It serves both the plain check (`_file_problem`) and the trusted reusable workflow caller (`_trusted_caller_file_checks`), so both are affected.

Source: finding J-004 of the project review of 2026-12-12.

## Objective
The `branches` and `branches-ignore` filters of a `pull_request` trigger are evaluated with GitHub's pattern syntax, and a pattern that cannot be evaluated with certainty never makes a check required.

## Scope
### In scope
- `*`: zero or more characters except `/`. `**`: zero or more of any character. `?`: zero or one, and `+`: one or more, of the preceding character or bracket. `[...]`: one character from a list or from `a-z`, `A-Z`, `0-9` ranges. `\`: the next character literally. A leading `!` negates. Matching is case-sensitive and covers the whole branch name.
- The existing order rule: a later `!pattern` removes an earlier match, and a later positive pattern adds it again.
- A pattern outside this syntax (for example an unclosed or empty bracket, a trailing `\`, or `?`/`+` at the start or after `*`) is uncertain: the file does not qualify, and the problem names the filter key and the pattern.

### Out of scope
- Repository selection globs (`exclude`, `only`, `profiles`, `required_status_checks`) and the `ubuntu-*` label match: they stay with `fnmatchcase`.
- `paths` filters and the `default_branch_push_only` rule, which compares the branch literally.

## Implementation plan
1. Read the filter pattern cheat sheet (linked in the references) and confirm the rules above; the page is the source of truth.
2. Add failing parametrized tests in `tests/test_rules_ruleset.py` next to `test_verify_check_branch_filter_follows_the_default_branch` (helpers `workflow`, `verify_problem`, `verify_rule`, `CALLER_JOB`). Cover the table above, `**`, ordered exclusion and re-inclusion, `branches-ignore`, an escaped character and the uncertain patterns. Cover the plain job and the trusted caller with the nested branch.
3. In `src/github_manager/rules/workflows.py`, replace the `fnmatchcase` call of `_branch_listed` with a matcher that translates one pattern to an anchored regular expression and escapes every literal character. Let it tell "no match" from "cannot be evaluated".
4. In `_filter_problem`, return a `_Stage.BRANCH_FILTER` problem for an uncertain pattern, so the plain check gets the manual finding and a caller is not trusted.
5. In the `repo_ruleset` section of `README.md`, state that the filters use GitHub's pattern syntax and that a pattern that cannot be evaluated is reported.

## Verification
- `uv run pytest tests/test_rules_ruleset.py -q --no-cov` — the new cases fail before the change and pass after it.
- `task dev:format && task verify` — every project gate passes (exit code 0).

## Dependencies and risks
- Effect on the fleet: where a filter matched only under the old syntax, the next `fix` run removes the check from the managed ruleset and reports a manual finding. This is the intended correction.
- Risk: patterns come from repository files. Reject a quantifier after a wildcard, so the generated expression has no nested repetition.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 With default branch release/team/main, the branches filter release/* does not qualify and release/** does, for a plain verify job and for a trusted caller
- [x] #2 The quantifiers ? and +, bracket lists and ranges, and an escaped special character follow GitHub's syntax, including the four cases of the table in the description
- [x] #3 A later matching !pattern disqualifies the file and a later matching positive pattern qualifies it again
- [x] #4 branches-ignore uses the same matcher: release/* does not exclude release/team/main and release/** does
- [x] #5 A pattern that cannot be evaluated never makes the check required or the caller trusted; for a plain job the manual finding names the filter key and the pattern
- [x] #6 Repository selection globs and required_status_checks globs behave as before
- [x] #7 The repo_ruleset section of README.md describes the pattern syntax and the uncertain case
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
Easy GitHub started implementation on feature/TASK-64-match-github-branch-filter-patterns-when-decidin.

Deviation from plan step 3: instead of one anchored regular expression per pattern, _filter_tokens splits the pattern into tokens (FILTER_TOKEN) and _pattern_matches tracks the set of reachable branch positions (_advance). This cannot backtrack, so overlapping repetitions such as 'a?'*40 from a repository file cannot stall the run; regression cases cover it. Validation on 2026-12-15: task dev:format && task verify exit 0 (1000 passed, 1 skipped, coverage 99.41%).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The branches and branches-ignore filters of a pull_request trigger are now evaluated with GitHub's filter pattern syntax instead of fnmatchcase: * does not cross /, ** does, ? and + quantify the preceding character or bracket, [...] takes alphanumerics and a-z/A-Z/0-9 ranges, \ escapes, a leading ! negates, and a later match wins. A pattern outside this syntax (unclosed/empty/reversed bracket, trailing \, ?/+ at the start or after * or another quantifier) is uncertain: _branch_filter_problem returns a BRANCH_FILTER problem naming the key and pattern, so the plain check gets a manual finding and a reusable workflow caller is not trusted. The matcher is a token list with set-of-positions matching (no backtracking). Repository selection globs, required_status_checks and the ubuntu-* label match still use fnmatchcase. README repo_ruleset section documents the syntax and the uncertain case. Tests: new parametrized cases in tests/test_rules_ruleset.py for the plain job, branches-ignore, uncertain patterns and the trusted caller. task dev:format && task verify exit 0. Fleet effect: filters that matched only under the old syntax will drop the check from managed rulesets on the next fix run, as intended.
<!-- SECTION:FINAL_SUMMARY:END -->
