---
id: TASK-72
title: >-
  Add a python_version rule that aligns requires-python with .python-version and
  reports Python images in Dockerfiles
status: Done
assignee: []
created_date: '2026-12-16T18:54:19Z'
updated_date: '2026-12-16T21:16:34Z'
labels: []
dependencies:
  - TASK-71
references:
  - src/github_manager/rules/renovate.py
  - src/github_manager/rules/base.py
  - src/github_manager/rules/__init__.py
  - tests/test_engine.py
  - README.md
  - github-manager.toml
priority: medium
type: feature
ordinal: 70000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
Owner decision (2026-12-16): `.python-version` is the only place with the full Python version.
- `pyproject.toml` has the matching minor range: `requires-python = ">=3.15,<3.16"`.
- A Dockerfile has no Python version: it installs the interpreter from `.python-version` with `uv python install`.

Today the repositories mix exact, open and capped `requires-python` values, and most Dockerfiles use a `python:` image with its own version. Updates then land separately, and an image with `UV_PYTHON_DOWNLOADS=never` fails to build when its interpreter differs from `.python-version`. The owner asked for a rule that fixes `pyproject.toml` in the compliance pull request and reports Dockerfiles.

`uv.lock` repeats the value, so changing only `pyproject.toml` breaks `uv sync --locked`. Checked on 2026-12-16 with uv 0.12.13: uv writes `>=3.15,<3.16` as `requires-python = "==3.15.*"`. Changing just these two lines passed `uv lock --check` on scratch copies of 19 real projects, including lock files with `resolution-markers`, and a following `uv lock` changed nothing. Running `uv` in the rule is therefore not needed; it could execute build code of a managed repository next to the fleet tokens.

## Objective
A new rule type `python_version` keeps `requires-python` on the minor version of `.python-version` and reports Dockerfiles that bring their own Python version.

## Scope
### In scope
- The rule type, its tests, its README subsection, and one `python-version` rule in `github-manager.toml`.
- Every `pyproject.toml` with a `[project]` table, at any depth. Its version comes from the `.python-version` in the same directory, otherwise in the nearest parent directory.
- The `uv.lock` in the directory of a fixed `pyproject.toml`.
- Option `exclude_paths`: list of shell globs (`fnmatchcase`) on repository paths, default `[]`. Matching `pyproject.toml` files and Dockerfiles are skipped, for example test fixtures or an image that stays on an older Python on purpose.

### Out of scope
- Writing a Dockerfile or `.python-version`.
- `target-version`, `python_version` and similar tool settings.
- Running `uv`, and writing to managed repositories during development.

## Behaviour
| Case | Result |
| --- | --- |
| `requires-python` equals `>=X.Y,<X.(Y+1)`, ignoring whitespace | no finding |
| any other `requires-python` | pull request finding; the value in `pyproject.toml` and, when the file exists, in `uv.lock` (`==X.Y.*`) is rewritten |
| no `.python-version` for a `pyproject.toml` | manual finding |
| `.python-version` is not a single `X.Y` or `X.Y.Z` | manual finding |
| `[project]` without `requires-python` | manual finding |
| invalid TOML, or an edit that cannot be verified, in either file | manual finding; neither file is written |
| Dockerfile with `FROM python:...` or `FROM ghcr.io/astral-sh/uv:...python...` | manual finding per file |
| the file tree cannot be listed | manual finding |
| repository without `pyproject.toml` and `.python-version` | no finding, Dockerfiles included |

Dockerfile names: the file name starts with `Dockerfile` or `Containerfile`, or ends with `.Dockerfile` or `.Containerfile`. `FROM` is case-insensitive and may have `--platform=...`; the `docker.io/` and `library/` prefixes of `python` count too. An image name built from an `ARG` is not resolved and gives no finding.

## Implementation plan
1. Read decision-2 and decision-7: rules use only the `Workspace` protocol, and changes that need a human decision are only reported.
2. Write failing tests in a new `tests/test_rules_python.py` with `make_workspace` for every row of the table, plus: CRLF files, a trailing comment on the `requires-python` line, nested projects with their own `.python-version`, `exclude_paths`, invalid options, and a second `apply` without findings.
3. Add `src/github_manager/rules/python.py` with the frozen dataclass `PythonVersion` (`type_name = "python_version"`), following `RenovatePreset` in `rules/renovate.py`. List files with `workspace.paths("")`. Parse with `tomllib`, replace only the quoted value on the `requires-python` line (in `pyproject.toml` the one in `[project]`, in `uv.lock` the top-level one), and accept the edit only when the re-parsed document differs from the original in that value alone.
4. Export the class in `src/github_manager/rules/__init__.py` and add it to `RULE_TYPES`.
5. In `tests/test_engine.py`, test with `FakeGitHub` that both files land in one compliance pull request, and that a Dockerfile finding is manual and writes nothing. Add the rule to the parameters of `test_a_single_file_rule_never_conflicts_with_itself`.
6. Add a `python_version` row and subsection under "Rule types" in `README.md`, with the Dockerfile pattern below.
7. Add the `python-version` rule to `github-manager.toml` for the `common` profile, with `exclude_paths` for test fixtures. Run the read-only `check` and give its findings to the owner, who decides on further exclusions before the merge.

Dockerfile pattern for the README (built and run on 2026-12-16; `UV_PYTHON_DOWNLOADS=never` must not be set in the builder stage):
```dockerfile
FROM ghcr.io/astral-sh/uv:0.13.16 AS uv
FROM debian:trixie-slim AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_INSTALL_DIR=/opt/python UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy
WORKDIR /app
COPY .python-version ./
RUN uv python install
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM debian:trixie-slim
COPY --from=builder /opt/python /opt/python
COPY --from=builder /app/.venv /app/.venv
```

## Verification
- `uv run pytest tests/test_rules_python.py tests/test_engine.py -q --no-cov` — the new tests fail before the change and pass after it.
- `uv run github-manager check` — read-only; the configuration loads and the findings match the table.
- In a scratch copy of a project fixed by the rule, `uv lock --check` exits with 0.
- `task dev:format && task verify` — exit code 0.

## Dependencies and risks
- The shared preset must already update `requires-python` together with `.python-version`; otherwise the capped range makes every new minor version update fail.
- After the merge, the scheduled `fix` opens pull requests in many repositories, and they auto-merge where `verify` is required. A too narrow range fails `verify` there and is not merged.
- A repository that supports several Python minor versions on purpose needs an `exclude` entry.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A requires-python other than the minor range of the applicable .python-version is rewritten to ">=X.Y,<X.(Y+1)", and nothing else in pyproject.toml changes, line endings and comments included
- [x] #2 The requires-python of a uv.lock next to a fixed pyproject.toml becomes "==X.Y.*" in the same pull request, and uv lock --check passes on the result
- [x] #3 When either file cannot be parsed or the edit cannot be verified, the finding is manual and neither file is written
- [x] #4 A nested project uses its own .python-version, otherwise the one in the nearest parent directory
- [x] #5 A missing or unsupported .python-version and a [project] table without requires-python give a manual finding
- [x] #6 A Dockerfile with a python image or a Python variant of the uv image gives a manual finding and is never written; one that follows the README pattern gives none
- [x] #7 Files matching exclude_paths give no finding, and a repository without pyproject.toml and .python-version complies
- [x] #8 A second run on the fixed files gives no pull request finding
- [x] #9 The rule type is exported, registered in RULE_TYPES, tested with MemoryWorkspace and FakeGitHub, documented in the README, and enabled in github-manager.toml
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
Easy GitHub started implementation on feature/TASK-72-add-a-python-version-rule-that-aligns-requires-p.

Finalization checks (2026-12-16):
- `uv run pytest tests/test_rules_python.py tests/test_engine.py tests/test_github.py -q --no-cov`: 456 passed.
- Latest `task dev:format && task verify`: exit 0, 1195 passed, 1 skipped, coverage 99.57% (rules/python.py 100%).
- Scratch project (no dependencies, `requires-python = ">=3.15"`, `.python-version` 3.15): the rule rewrote pyproject.toml to ">=3.15,<3.16" and uv.lock to "==3.15.*"; `uv lock --check --offline` exited 0; a second run gave no finding.
- Read-only `uv run github-manager check`: the configuration loads; python-version findings are `fix` for requires-python values and `manual` for Dockerfiles with python/uv-python images and for pyproject.toml files without a .python-version. The owner reviews these findings and decides on further exclusions before the merge (not automatable, the user checks it after the workflow).
- Unreadable content: added `UnreadableContentError` in rules/base.py (the client's `_UnreadableContentError` subclasses it) so the rule reports such files as manual and writes nothing of that project.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Added the `python_version` rule (src/github_manager/rules/python.py): every pyproject.toml with a [project] table gets `requires-python = ">=X.Y,<X.(Y+1)"` from the nearest `.python-version`, and the uv.lock next to it gets `"==X.Y.*"` in the same compliance pull request. Only the quoted value is replaced, and an edit is accepted only when the re-parsed TOML differs in that value alone; otherwise, and for invalid TOML, unreadable files, missing/unsupported .python-version or missing requires-python, the finding is manual and nothing is written. Dockerfiles/Containerfiles with a `python` image or a Python variant of the uv image are reported as manual. `exclude_paths` skips matching files. The rule is exported, in RULE_TYPES, documented in README with the Dockerfile pattern, and enabled for the `common` profile.

Verification: rule/engine/client tests 456 passed; full `task verify` exit 0 (1195 passed, coverage 99.57%); scratch `uv lock --check` exit 0 after the fix; read-only `check` loads the configuration.

Risks/follow-ups: after the merge, the scheduled `fix` opens PRs in many repositories; the owner should review the `check` findings (e.g. pyproject.toml files without .python-version, deliberately older Dockerfile images) and add exclusions before merging.
<!-- SECTION:FINAL_SUMMARY:END -->
