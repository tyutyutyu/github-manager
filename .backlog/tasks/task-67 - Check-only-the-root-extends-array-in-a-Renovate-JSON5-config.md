---
id: TASK-67
title: Check only the root extends array in a Renovate JSON5 config
status: Done
assignee: []
created_date: '2026-12-12T21:30:09Z'
updated_date: '2026-12-15T22:54:51Z'
labels: []
dependencies: []
references:
  - src/github_manager/rules/renovate.py
  - tests/test_rules_renovate.py
  - README.md
priority: medium
type: bug
ordinal: 65000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
`renovate_preset` does not rewrite a `.json5` config; it only checks whether the config extends the shared preset. `_json5_extends` in `src/github_manager/rules/renovate.py` returns the first `extends` array at any depth, and its docstring states this shortcut. An `extends` inside a `packageRules` item configures only the matched packages, so it must not count.

Confirmed on 2026-12-12 with the preset `central`; the result is wrong in both directions and depends on the property order:

| Config | Today | Correct |
| --- | --- | --- |
| `{packageRules:[{extends:['central']}],extends:['other']}` | passes | manual finding |
| `{packageRules:[{extends:['x']}],extends:['central']}` | manual finding | passes |

The existing tests in `tests/test_rules_renovate.py` cover comments and whole-string matches, not the nesting.

Source: finding J-007 of the project review of 2026-12-12.

## Objective
A `.json5` config passes exactly when the `extends` array of its root object contains the preset, whatever the property order.

## Scope
### In scope
- Only an `extends` key directly in the root object counts; the key may be unquoted, single-quoted or double-quoted, as today.
- Only string items directly in that array count.

### Out of scope
- `.json` configs: they are parsed with `json.loads` and already use the root key.
- Rewriting `.json5` files, and decoding escape sequences in strings (the documented limit stays).
- A JSON5 parser: it would add a runtime dependency to the job that runs with the fleet tokens.

## Implementation plan
1. Add failing cases to the two parametrized tests `test_renovate_accepts_json5_that_extends_the_preset` and `test_renovate_reports_json5_that_does_not_extend_the_preset`: nested-only and root-only matches, each with the root `extends` before and after `packageRules`; an object with `extends` nested directly under another root key; and braces or brackets inside strings and comments.
2. In `src/github_manager/rules/renovate.py`, add `{` and `}` to the `punct` group of `_JSON5_TOKEN` and track the object and array depth in `_json5_extends`, so that a key counts only at the depth of the root object. Strings and comments are already separate tokens, so brackets inside them do not change the depth.
3. Update the docstring of `_json5_extends`, and state in the `renovate_preset` section of `README.md` that only the root `extends` counts.

## Verification
- `uv run pytest tests/test_rules_renovate.py -q --no-cov` — the new cases fail before the change and pass after it.
- `task dev:format && task verify` — every project gate passes (exit code 0).

## Dependencies and risks
- No dependency.
- Effect on the fleet: a repository whose `.json5` config has the preset only in a nested object gets a manual finding on the next run. This is the intended correction.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A config whose preset is only in a nested extends gets the manual finding, with the root extends before it, after it and absent
- [x] #2 A config whose root extends contains the preset passes, with nested extends arrays before and after it
- [x] #3 Braces and brackets inside strings and comments do not change the result
- [x] #4 Quoted and unquoted extends keys, trailing commas and comments keep working as before
- [x] #5 No .json5 file is written in any case
- [x] #6 The renovate_preset section of README.md says that only the root extends counts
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
Easy GitHub started implementation on feature/TASK-67-check-only-the-root-extends-array-in-a-renovate.

Validation: uv run pytest tests/test_rules_renovate.py -q --no-cov -> 38 passed; task dev:format && task verify -> exit 0 (1069 passed, 1 skipped, coverage 99.54%). Known limit (non-blocking): the // comment token still ends only at LF (unchanged from base), so a line comment ended by a lone CR, U+2028 or U+2029 can hide brackets and skew the depth count; LF and CRLF files work.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
_json5_extends now tracks object/array depth ({ } added to the tokenizer punctuation) and accepts an extends key only directly in the root object; _direct_strings collects only string items directly in that array. A nested extends (e.g. in packageRules) no longer passes or hides the root one, regardless of property order. Brackets in strings and comments do not affect depth. Docstring and README renovate_preset section updated. Tests: new cases in the two parametrized JSON5 tests (nested-only with root before/after/absent, root match with nested before/after, brackets in strings/comments, nested arrays), plus an assertion that no .json5 file is written. Verification: targeted tests 38 passed; task verify exit 0. Risk: repos whose preset is only in a nested extends now get a manual finding (intended). Follow-up candidate: end // comments also at CR/U+2028/U+2029.
<!-- SECTION:FINAL_SUMMARY:END -->
