---
id: TASK-67
title: Check only the root extends array in a Renovate JSON5 config
status: To Do
assignee: []
created_date: '2026-12-12T21:30:09Z'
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
- [ ] #1 A config whose preset is only in a nested extends gets the manual finding, with the root extends before it, after it and absent
- [ ] #2 A config whose root extends contains the preset passes, with nested extends arrays before and after it
- [ ] #3 Braces and brackets inside strings and comments do not change the result
- [ ] #4 Quoted and unquoted extends keys, trailing commas and comments keep working as before
- [ ] #5 No .json5 file is written in any case
- [ ] #6 The renovate_preset section of README.md says that only the root extends counts
<!-- AC:END -->

## Definition of Done
<!-- DOD:BEGIN -->
- [ ] #1 Every acceptance criterion is satisfied and covered by the named tests
- [ ] #2 task dev:format && task verify exits 0
- [ ] #3 README changes named in the plan are made and match the behaviour
- [ ] #4 The final diff contains no unrelated changes, temporary files or secrets
<!-- DOD:END -->
