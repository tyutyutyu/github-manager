---
id: TASK-71
title: >-
  Update .python-version and requires-python together in the shared Renovate
  preset
status: Done
assignee: []
created_date: '2026-12-16T18:53:47Z'
updated_date: '2026-12-16T19:27:23Z'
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
- [x] #1 In a lookup run, .python-version and an exact requires-python (==X.Y.Z) get the same new version on the same branch
- [x] #2 In a lookup run, a patch release leaves requires-python ">=3.15,<3.16" unchanged and updates .python-version
- [x] #3 In a lookup run, a new minor version moves requires-python ">=3.14,<3.15" to ">=3.15,<3.16" on the same branch as .python-version
- [x] #4 In a lookup run, an open range such as ">=3.14" is neither pinned nor changed
- [x] #5 Python minor version updates still have automerge disabled
- [x] #6 renovate-config-validator --strict accepts renovate/default.json
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-71-update-python-version-and-requires-python-togeth.

Finalization verification (2026-12-16, Renovate from npx):
- `renovate-config-validator --strict renovate/default.json`: "Config validated successfully", exit 0.
- Lookup run (`--platform=local --dry-run=lookup`, preset via RENOVATE_CONFIG_FILE) in a temporary Git repository with the four table cases: exact `==3.15.2` -> `==3.15.3`, `>=3.14,<3.15` -> `>=3.15,<3.16` (minor), `>=3.15,<3.16` and `>=3.14` -> no updates (no pin); every `.python-version` -> 3.15.3. All updates on branch `renovate/python-version`, all with releaseTimestamp 2026-12-11T11:08:16.507Z; 8 docker lookups, so requires-python uses the docker datasource.
- The only WARN was "Unknown error fetching default owner preset", expected on the local platform.
- `task dev:format && task verify`: exit 0 (1099 passed, 1 skipped, 99.55% coverage).
- Known minor risk: pep440 also accepts the floating X.Y Docker tag for requires-python; at the first release of a new minor version a brief timestamp gap between X.Y and X.Y.0 could split the update for one run. Not automerged and self-correcting; possible follow-up: allowedVersions restricted to X.Y.Z.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Replaced the rule that disabled `requires-python` in `renovate/default.json` with one that looks it up in the docker datasource (the same source as `.python-version`), with pep440 versioning and rangeStrategy `replace`, and added a `python version` group for the pyenv and pep621 `python` dependencies. The existing rule that disables automerge for Python minor updates is unchanged, so new minor versions still need a manual merge.

Why: `.python-version` updates failed `verify` where `requires-python` was exact or capped, because the two came from different sources and requires-python was disabled.

Verification: strict config validation passed; a local lookup run reproduced all four table cases on `renovate/python-version` with identical release timestamps; `task dev:format && task verify` exited 0.

Risks/follow-ups: the preset applies to every managed repository once on `main`; check the first real Renovate PR for changed `.python-version`, `pyproject.toml` and `uv.lock`. Minor: the X.Y floating tag could briefly be chosen for requires-python at a new minor release (optional `allowedVersions` follow-up).
<!-- SECTION:FINAL_SUMMARY:END -->
