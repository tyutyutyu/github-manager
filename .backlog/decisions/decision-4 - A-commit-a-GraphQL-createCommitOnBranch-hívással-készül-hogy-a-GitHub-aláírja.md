---
updated_date: '2026-12-06T00:13:52Z'
id: decision-4
title: A commit a GraphQL createCommitOnBranch hívással készül, hogy a GitHub aláírja
date: '2026-11-13T20:22:00Z'
status: accepted
---
## Context
<!-- SECTION:CONTEXT:BEGIN -->
A kezelt repók rulesetjei és a felhasználók elvárhatják az aláírt commitokat; a REST git-adatbázis API-val készült commitot a GitHub nem írja alá.

Sources:
- `src/github_manager/github.py` — `GitHub.commit_files`, a `createCommitOnBranch` mutáció.
- `src/github_manager/engine.py` — `GitHubApi.commit_files`, `_rebuild_branch`.
<!-- SECTION:CONTEXT:END -->
## Decision
<!-- SECTION:DECISION:BEGIN -->
A fájlváltozások commitja a GraphQL `createCommitOnBranch` mutációval készül (`GitHub.commit_files`), így a GitHub aláírja és ellenőrzöttként jelöli.
<!-- SECTION:DECISION:END -->
## Consequences
<!-- SECTION:CONSEQUENCES:BEGIN -->
- A mutáció létező ágat igényel, ezért a commit az ideiglenes staging ágon készül (`_rebuild_branch`).
- A commit a várt fej-SHA-hoz kötött (`expectedHeadOid`), így párhuzamos módosításnál hibával áll le.
<!-- SECTION:CONSEQUENCES:END -->
