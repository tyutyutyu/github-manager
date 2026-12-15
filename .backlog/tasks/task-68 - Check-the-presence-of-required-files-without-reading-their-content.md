---
id: TASK-68
title: Check the presence of required files without reading their content
status: Done
assignee: []
created_date: '2026-12-12T21:30:12Z'
updated_date: '2026-12-15T23:06:43Z'
labels: []
dependencies: []
references:
  - src/github_manager/rules/files.py
  - src/github_manager/rules/base.py
  - src/github_manager/engine.py
  - src/github_manager/github.py
  - tests/conftest.py
  - tests/test_rules_files.py
  - tests/test_engine.py
  - tests/test_github.py
  - README.md
priority: medium
type: bug
ordinal: 66000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Context
`required_files` is documented as an existence check, but `RequiredFiles.apply` (`src/github_manager/rules/files.py`) calls `workspace.read(path)`. For a path that is in the file tree, `RemoteWorkspace.original` (`src/github_manager/engine.py`) downloads the content, and `GitHub._read_contents` (`src/github_manager/github.py`) raises for content that is not UTF-8 or too large for the contents API.

An existing binary or large file thus turns the whole repository into an `error` (confirmed with the fakes on 2026-12-12), and every present file costs one request although the tree already answers the question.

Source: finding J-008 of the project review of 2026-12-12.

## Objective
`required_files` decides the presence of a file without reading its content, and a failed lookup is an error, not a missing file.

## Scope
### In scope
- A presence operation in the `Workspace` protocol (`src/github_manager/rules/base.py`), in `RemoteWorkspace` and in `MemoryWorkspace`.
- Order of the answer: a file written earlier in the run is present; otherwise the file tree decides when it was listed; otherwise one metadata request per path, at most once per evaluation.
- What counts as a file: a blob entry of the commit, including a symbolic link. A directory or a submodule does not count. This equals what `GitHub.tree_paths` lists today.
- A failed metadata request raises `GitHubError`, so the repository is reported as `error`.

### Out of scope
- Other rules that read a file and need its content (`agent_files`, `renovate_preset`, `file_sync`).
- The options of `required_files` and the text of its finding.

## Implementation plan
1. Write the failing tests first:
   - `tests/test_rules_files.py` (`make_workspace`): a present, a pending and a missing file;
   - `tests/test_engine.py`: a listed file whose `read_file` raises (the path `broken` in `FakeGitHub`), and an unlistable tree (`tree_listable=False`) with a present file, a missing file and a failing lookup. Assert that `fake_github.calls` has no `read` entry.
2. Add the operation to the protocol with a docstring that says what counts as a file and that failures raise. Implement it in `RemoteWorkspace` from `_written`, `_paths` and the metadata fallback, and in `MemoryWorkspace`.
3. `src/github_manager/github.py`: add the metadata lookup for a path at a commit, and add it to the `GitHubApi` protocol and `FakeGitHub`. The GraphQL query `repository(owner, name) { object(expression: "<sha>:<path>") { __typename } }` fits: it answers `Blob`, `Tree` or `null` without content (checked 2026-12-12 on this repository). A `null` repository must raise. Do not use the contents endpoint: it returns the content of small files and refuses very large ones.
4. Use the operation in `RequiredFiles.apply`.
5. In the `required_files` section of `README.md`, state that the content is never read, so binary and large files are fine, and that a directory does not count.

## Verification
- `uv run pytest tests/test_rules_files.py tests/test_engine.py tests/test_github.py -q --no-cov` — the new tests fail before the change and pass after it.
- `task dev:format && task verify` — every project gate passes (exit code 0).

## Dependencies and risks
- Read decision-2 first: rules reach GitHub only through the `Workspace` protocol.
- Risk: a GraphQL request is a `POST`, which the client does not retry after a server error. It is needed only when the tree is not available, and the next run repeats it.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 A listed file whose content cannot be read (binary or too large) is present: no finding, no error and no content request
- [x] #2 A file written by an earlier rule of the run is present
- [x] #3 A path that is missing from a listed tree gives one manual finding and no request for that path
- [x] #4 When the tree cannot be listed, the presence comes from a metadata request without content: a present file has no finding and a missing one has one manual finding
- [x] #5 When that metadata request fails, the repository is reported as error and the file is not reported as missing
- [x] #6 A directory or a submodule at the path does not count as a file, and a symbolic link does
- [x] #7 The required_files section of README.md describes the presence check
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
Easy GitHub started implementation on feature/TASK-68-check-the-presence-of-required-files-without-rea.

Finalization 2026-12-16: targeted tests (tests/test_rules_files.py, tests/test_engine.py, tests/test_github.py) 446 passed; task verify exit 0 (includes ruff format --check, so dev:format would change nothing). Presence order in RemoteWorkspace.file_exists: pending writes, listed tree, then one cached GraphQL __typename lookup per path; only Blob counts.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
required_files now decides presence via a new Workspace.file_exists operation instead of reading content. RemoteWorkspace answers from pending writes, then the listed tree (blob entries, symlinks included, no submodules), and otherwise from one cached GraphQL object-type lookup per path (GitHub.file_exists; only Blob counts, a null repository or GraphQL error raises GitHubError so the repo is reported as error). MemoryWorkspace and FakeGitHub implement it; README's required_files section documents the behaviour. Verification: new tests in test_rules_files.py, test_engine.py and test_github.py; task verify exits 0 (1084 passed, 1 skipped, 99.54% coverage). Risk: the GraphQL POST is not retried after a server error; it is used only when the tree is unlistable.
<!-- SECTION:FINAL_SUMMARY:END -->
