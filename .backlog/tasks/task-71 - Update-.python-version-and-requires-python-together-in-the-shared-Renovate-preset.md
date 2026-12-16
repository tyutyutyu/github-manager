---
id: TASK-71
title: >-
  Update .python-version and requires-python together in the shared Renovate
  preset
status: To Do
assignee: []
created_date: '2026-12-16T18:53:47Z'
labels: []
dependencies: []
references:
  - renovate/default.json
  - https://docs.renovatebot.com/modules/manager/pep621/
priority: medium
type: enhancement
ordinal: 69000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Python version updates arrive in pieces. `renovate/default.json` disables the `requires-python` dependency of the `pep621` manager (commit c634938), because the preset-wide `rangeStrategy: pin` rewrote ranges to an exact version. So a `.python-version` update fails `verify` in every repository whose `requires-python` is exact (`==3.15.2`), and a new minor version would fail with a capped range too.

Owner decision (2026-12-16): `.python-version` is the only place with the full Python version. `pyproject.toml` holds only the minor range (`>=3.15,<3.16`), and Dockerfiles hold no Python version at all.

Facts checked on 2026-12-16 with Renovate 45.39.1:
- The `pyenv` manager looks `.python-version` up as a Docker tag of `python`; `pep621` looks `requires-python` up in the `python-version` datasource. Different sources release at different times.
- A group does not wait for its slowest member: updates held back by `minimumReleaseAge` are dropped from the group branch (`generateBranchConfig` in `lib/workers/repository/updates/generate.ts`). Both dependencies therefore need the same source, not only the same group.
- A `--platform=local --dry-run=lookup` run with the rules below put every update on the branch `renovate/python-version`, with the same release timestamp for the same version.

| `requires-python` | `.python-version` | Result |
| --- | --- | --- |
| `>=3.15,<3.16` | 3.15.2 | range unchanged, file to 3.15.3 |
| `>=3.14,<3.15` | 3.14.10 | `>=3.15,<3.16` and 3.15.3 |
| `==3.15.2` | 3.15.2 | `==3.15.3` and 3.15.3 |
| `>=3.14` | 3.15.2 | range unchanged, file to 3.15.3 |

## Objective
The shared preset updates `.python-version` and, only when the new version is outside it, `requires-python` in one pull request.

## Scope
### In scope
- The Python rules in `renovate/default.json`.

### Out of scope
- Writing to managed repositories, and the rule that enforces the convention (separate task).
- A custom manager for Python versions in Dockerfiles: the convention removes them.
- The other preset rules, including the 3 day `minimumReleaseAge`.

## Implementation plan
1. In `renovate/default.json`, replace the `packageRules` item that disables `requires-python` with an item for `matchManagers: ["pep621"]` and `matchDepTypes: ["requires-python"]` that sets `overrideDatasource: "docker"`, `versioning: "pep440"` and `rangeStrategy: "replace"`. Its description says why: the same source as `.python-version`, and no pinning.
2. Add an item for `matchManagers: ["pyenv", "pep621"]` and `matchPackageNames: ["python"]` with `groupName: "python version"`.
3. Keep the "Do not automerge Python minor version updates" item. A group auto-merges only when all its updates do, so a new minor version still needs a manual merge.
4. Validate the file, then repeat the lookup run in a temporary Git repository that holds the four cases of the table. Pass the preset through `RENOVATE_CONFIG_FILE`; the local platform cannot resolve `local>` presets.

## Verification
- `npx --yes -p renovate renovate-config-validator --strict renovate/default.json` — the preset is valid.
- `RENOVATE_CONFIG_FILE=<repo>/renovate/default.json LOG_LEVEL=debug npx --yes renovate --platform=local --dry-run=lookup` in the temporary repository — the `packageFiles with updates` log entry shows the results of the table.
- `task dev:format && task verify` — exit code 0.

## Dependencies and risks
- The preset applies to every managed repository as soon as it is on `main`.
- The lookup run does not write files. Check the first real Renovate pull request for a changed `.python-version` and, for an exact `requires-python`, changed `pyproject.toml` and `uv.lock`.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 In a lookup run, .python-version and an exact requires-python (==X.Y.Z) get the same new version on the same branch
- [ ] #2 In a lookup run, a patch release leaves requires-python ">=3.15,<3.16" unchanged and updates .python-version
- [ ] #3 In a lookup run, a new minor version moves requires-python ">=3.14,<3.15" to ">=3.15,<3.16" on the same branch as .python-version
- [ ] #4 In a lookup run, an open range such as ">=3.14" is neither pinned nor changed
- [ ] #5 Python minor version updates still have automerge disabled
- [ ] #6 renovate-config-validator --strict accepts renovate/default.json
<!-- AC:END -->
